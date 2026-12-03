"""Acquire the frozen 12-pair case windows, using the validated pilot reader."""
import argparse
import bz2
import json
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import requests
from precursor_satellite_nwp_pilot import (UTC,WAWP,BUCKET,API,SURFACE,sat_key,numeric_crop,digest,now,write_json)


def get_response(session,url,params=None):
    for attempt in range(2):
        try:
            r=session.get(url,params=params,timeout=(10,50))
            if r.status_code<500 or attempt==1:return r
        except requests.RequestException:
            if attempt==1:raise
        time.sleep(2)


def satellite_case(anchor,out):
    out.mkdir(parents=True,exist_ok=True)
    times=[anchor+timedelta(minutes=m) for m in range(-360,121,10)]
    lats=np.arange(-2.9,-5.201,-.02);lons=np.arange(120.5,122.501,.02)
    manifest=[];arrays=[];session=requests.Session()
    with tempfile.TemporaryDirectory() as tmp:
        for t in times:
            # JMA switched H9 -> H8 on 12 Oct 2025 13 UTC and reversed
            # on 26 Nov 2025 05 UTC. Source: JMA operational pause bulletin.
            h8=datetime(2025,10,12,13,tzinfo=UTC)<=t<datetime(2025,11,26,5,tzinfo=UTC)
            key=sat_key(t).replace('HS_H09_','HS_H08_') if h8 else sat_key(t)
            bucket=BUCKET.replace('himawari9','himawari8') if h8 else BUCKET
            url=bucket+'/'+key;info={'scan_nominal_utc':t.isoformat(),'url':url,'platform':'H08' if h8 else 'H09'};bt=np.full((len(lats),len(lons)),np.nan,dtype=np.float32)
            scheduled=(t.hour,t.minute) in ((2,40),(14,40))
            try:
                r=get_response(session,url);info['http_status']=r.status_code
                if r.status_code==404 and scheduled:
                    info.update(status='scheduled_absence')
                else:
                    r.raise_for_status();raw=r.content
                    if len(raw)>32*1024**2:raise ValueError('unexpected segment size')
                    info.update(downloaded_at_utc=now(),bytes=len(raw),sha256=digest(raw),last_modified=r.headers.get('Last-Modified'))
                    p=Path(tmp)/Path(key).name.removesuffix('.bz2');p.write_bytes(bz2.decompress(raw))
                    try:bt,detail=numeric_crop(p,lats,lons)
                    finally:p.unlink(missing_ok=True)
                    info.update(detail,status='accepted',coverage=float(np.isfinite(bt).mean()))
            except Exception as exc:
                bt[:]=np.nan;info.update(status='failed',error=f'{type(exc).__name__}: {exc}');print(t,info['error'],flush=True)
            manifest.append(info);arrays.append(bt)
    write_json(out/'satellite_manifest.json',{'anchor_utc':anchor.isoformat(),'requested':len(times),'accepted':sum(x['status']=='accepted' for x in manifest),'scheduled_absence':sum(x['status']=='scheduled_absence' for x in manifest),'frames':manifest})
    np.savez_compressed(out/'B13_crop_K.npz',brightness_temperature=np.stack(arrays),lat=lats,lon=lons,scan_nominal_utc=np.array([x['scan_nominal_utc'] for x in manifest]))


def nwp(pairs,out):
    out.mkdir(parents=True,exist_ok=True);session=requests.Session();manifest=[];seen=set()
    # Two preceding 00/12 UTC cycles, newest eligible under 8 h lag at T-3,
    # older for the 12 h lag sensitivity; no 06/18 requests for 2024/25.
    for pair in pairs:
        for role in ('event','control'):
            anchor=datetime.fromisoformat(pair[role]);cut=anchor-timedelta(hours=11);latest=cut.replace(hour=12*(cut.hour//12),minute=0,second=0,microsecond=0)
            for init in (latest,latest-timedelta(hours=12)):
                if init in seen:continue
                seen.add(init);params=dict(latitude=WAWP[0],longitude=WAWP[1],models='ecmwf_ifs',run=init.strftime('%Y-%m-%dT%H:%M'),hourly=','.join(SURFACE),forecast_hours=61,timezone='UTC',wind_speed_unit='kn',precipitation_unit='mm')
                info={'init_utc':init.isoformat(),'assumed_available_utc':(init+timedelta(hours=8)).isoformat(),'provenance':'historical provider archive; vintage and historical delivery not independently authenticated'}
                try:
                    r=get_response(session,API,params);info['http_status']=r.status_code;info['url']=r.url
                    if r.status_code==429:
                        info.update(status='rate_limited',provider_message=r.text[:500]);manifest.append(info);write_json(out/'manifest.json',manifest);return
                    if not r.ok:info['provider_message']=r.text[:500]
                    r.raise_for_status();p=r.json();raw=r.content;data=p['hourly'];units=p['hourly_units'];times=[datetime.fromisoformat(x).replace(tzinfo=UTC) for x in data['time']]
                    assert p['utc_offset_seconds']==0 and times[0]==init and all(b-a==timedelta(hours=1) for a,b in zip(times,times[1:]))
                    assert units['precipitation']=='mm' and units['cape']=='J/kg' and units['wind_speed_10m']=='kn' and units['temperature_2m']=='°C'
                    assert all(len(data[k])==len(times) for k in SURFACE)
                    assert abs(p['latitude']-WAWP[0])<.25 and abs(p['longitude']-WAWP[1])<.25
                    assert all(v is None or v>=0 for v in data['precipitation'])
                    filename=f'IFS9_{init:%Y%m%dT%H%M}.json';(out/filename).write_bytes(raw);info.update(status='accepted',file=filename,sha256=digest(raw),retrieved_at_utc=now(),valid_hours=len(times),grid=[p['latitude'],p['longitude']])
                except Exception as exc:
                    info.update(status='failed',error=f'{type(exc).__name__}: {exc}');print(init,info['error'],flush=True)
                manifest.append(info);write_json(out/'manifest.json',manifest);time.sleep(1.4)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['satellite','nwp']);p.add_argument('--pairs',type=Path,required=True);p.add_argument('--pair');p.add_argument('--out',type=Path,required=True);a=p.parse_args();pairs=json.loads(a.pairs.read_text())
    if a.mode=='satellite':
        item=next(x for x in pairs if x['pair']==a.pair)
        for role in ('event','control'):satellite_case(datetime.fromisoformat(item[role]),a.out/item['pair']/role)
    else:nwp(pairs,a.out)
