"""Bounded public-data pilot for WAWP. Research only, no credentials or deployment."""
import argparse
import bz2
import hashlib
import json
import tempfile
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
import csv

import numpy as np
import requests

UTC = timezone.utc
WAWP = (-4.338158, 121.524047)
POMALAA = (-4.18, 121.60)  # approximate, excluded from quantitative verification
DATES = ('2024-06-15', '2024-06-29', '2026-10-31')
BUCKET = 'https://noaa-himawari9.s3.amazonaws.com'
API = 'https://single-runs-api.open-meteo.com/v1/forecast'


def digest(b):
    return hashlib.sha256(b).hexdigest()


def now():
    return datetime.now(UTC).isoformat()


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False))


def day_start(day):
    return datetime.fromisoformat(day).replace(tzinfo=UTC)


def sat_key(t):
    return ('AHI-L1b-FLDK/'+t.strftime('%Y/%m/%d/%H%M/')+
            'HS_H09_'+t.strftime('%Y%m%d_%H%M')+'_B13_FLDK_R20_S0610.DAT.bz2')


def numeric_crop(path, lats, lons):
    import xarray as xr
    from satpy import Scene
    scn = Scene(reader='ahi_hsd', filenames=[str(path)])
    scn.load(['B13'], calibration='brightness_temperature', pad_data=False)
    data = scn['B13']
    if data.attrs.get('units') not in ('K', 'kelvin'):
        raise ValueError(f"Unexpected brightness temperature units: {data.attrs.get('units')}")
    area = data.attrs['area']
    lon, lat = np.meshgrid(lons, lats)
    x, y = area.get_array_indices_from_lonlat(lon, lat)
    missing = np.ma.getmaskarray(x) | np.ma.getmaskarray(y)
    x = np.ma.filled(x, 0).astype(int)
    y = np.ma.filled(y, 0).astype(int)
    if (x < 0).any() or (x >= data.sizes['x']).any() or (y < 0).any() or (y >= data.sizes['y']).any():
        raise ValueError('crop outside segment')
    bt = np.asarray(data.isel(x=xr.DataArray(x, dims=('row','col')), y=xr.DataArray(y, dims=('row','col'))).compute().values, dtype=np.float32)
    bt[missing | ~np.isfinite(bt) | (bt < 150) | (bt > 350)] = np.nan
    if np.isfinite(bt).mean() < .95:
        raise ValueError('crop coverage below 95%; determine required segment(s)')
    return bt, {'source_start': str(data.attrs.get('start_time')), 'source_end': str(data.attrs.get('end_time')), 'source_shape': list(data.shape), 'area': str(area.area_id), 'units': 'K'}


def distance_grid(lats, lons):
    lon, lat = np.meshgrid(lons, lats)
    dlat = np.radians(lat-WAWP[0]); dlon = np.radians(lon-WAWP[1])
    a = np.sin(dlat/2)**2+np.cos(np.radians(lat))*np.cos(np.radians(WAWP[0]))*np.sin(dlon/2)**2
    return 6371*2*np.arcsin(np.sqrt(a))


def satellite(day, out, step):
    start = day_start(day)
    # Fixed 00:00–15:00 UTC window, including endpoints. 0.02-degree grid.
    times = [start+timedelta(minutes=m) for m in range(0,901,step)]
    lats = np.arange(-2.9,-5.201,-.02); lons = np.arange(120.5,122.501,.02)
    distance=distance_grid(lats,lons); arrays=[]; manifest=[]; records=[]
    s=requests.Session(); last=None; last_time=None
    with tempfile.TemporaryDirectory() as tmp:
        for t in times:
            key=sat_key(t); url=BUCKET+'/'+key; info={'scan_nominal_utc':t.isoformat(),'url':url}
            bt=np.full((len(lats),len(lons)),np.nan,dtype=np.float32)
            try:
                r=s.get(url,timeout=(10,55));r.raise_for_status();raw=r.content
                if len(raw)>32*1024**2: raise ValueError('unexpected segment size')
                info.update(downloaded_at_utc=now(),bytes=len(raw),sha256=digest(raw),last_modified=r.headers.get('Last-Modified'))
                p=Path(tmp)/Path(key).name.removesuffix('.bz2'); p.write_bytes(bz2.decompress(raw))
                try: bt,detail=numeric_crop(p,lats,lons)
                finally: p.unlink(missing_ok=True)
                info.update(detail,status='accepted',coverage=float(np.isfinite(bt).mean()))
                rec={'scan_nominal_utc':t.isoformat(),'coverage':info['coverage']}
                for radius in (25,50,100):
                    values=bt[distance<=radius];valid=np.isfinite(values)
                    rec[f'valid_fraction_{radius}km']=float(valid.mean())
                    rec[f'min_bt_{radius}km']=float(np.nanmin(values)) if valid.any() else None
                    rec[f'cold_fraction_235K_{radius}km']=float((values[valid]<235).mean()) if valid.any() else None
                cold=(bt<235)&np.isfinite(bt)
                rec['nearest_cold_pixel_km']=float(distance[cold].min()) if cold.any() else None
                # Fixed pixel cooling: motion/arrival must be separately tested; no object tracking claim.
                if last is not None and (t-last_time)==timedelta(minutes=step):
                    v=(bt-last)[distance<=50];rec['fixed_pixel_bt_change_50km_p10']=float(np.nanpercentile(v,10)) if np.isfinite(v).any() else None
                last=bt;last_time=t;records.append(rec)
            except Exception as exc:
                info.update(status='failed',error=f'{type(exc).__name__}: {exc}')
                print(day,t.isoformat(),info['error'],flush=True)
                # Avoid a long series of identical parsing errors; once a real crop succeeds,
                # continue across individual absent or corrupt frames.
                if not records and len(manifest)>=2:
                    manifest.append(info);arrays.append(bt);break
            manifest.append(info);arrays.append(bt)
            if len(records)%12==0: print(day,t.isoformat(),'accepted',len(records),flush=True)
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/'satellite_manifest.json',{'day':day,'requested':len(times),'attempted':len(manifest),'accepted':len(records),'step_minutes':step,'bbox':[120.5,-5.2,122.5,-2.9],'nominal_times_are_not_receipt_times':True,'frames':manifest})
    np.savez_compressed(out/'B13_crop_K.npz',brightness_temperature=np.stack(arrays),lat=lats,lon=lons,scan_nominal_utc=np.array([x['scan_nominal_utc'] for x in manifest]))
    if records:
        import pandas as pd
        pd.DataFrame(records).to_csv(out/'satellite_features.csv',index=False)
    if len(records)!=len(times): print('Incomplete window; missing or unattempted times retained in manifest',flush=True)


SURFACE=['temperature_2m','dew_point_2m','relative_humidity_2m','pressure_msl','precipitation','wind_speed_10m','wind_direction_10m','wind_gusts_10m','cape','cloud_cover','cloud_cover_low','cloud_cover_mid','cloud_cover_high']


def nwp(out):
    out.mkdir(parents=True,exist_ok=True);s=requests.Session();manifest=[];rows=[]
    for day in DATES:
        start=day_start(day)
        for h in (-24,-18,-12,-6,0,6,12):
            init=start+timedelta(hours=h)
            params=dict(latitude=WAWP[0],longitude=WAWP[1],models='ecmwf_ifs',run=init.strftime('%Y-%m-%dT%H:%M'),hourly=','.join(SURFACE),forecast_hours=49,timezone='UTC',wind_speed_unit='kn',precipitation_unit='mm')
            info=dict(day=day,model='ecmwf_ifs',initialization_utc=init.isoformat(),assumed_available_utc=(init+timedelta(hours=8)).isoformat(),availability='8h assumption; actual historical receipt not established',historical_provenance='potential hindcast' if day<'2026-05-12' else 'archived run; actual vintage not independently checked')
            try:
                r=s.get(API,params=params,timeout=(10,45)); info['url']=r.url
                if r.status_code==429:
                    info.update(status='rate_limited',provider_message=r.text[:500]);manifest.append(info)
                    write_json(out/'nwp_manifest.json',manifest)
                    if rows:
                        with (out/'nwp_hourly.csv').open('w',newline='') as file:
                            w=csv.DictWriter(file,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
                    return
                if not r.ok: info['provider_message']=r.text[:500]
                r.raise_for_status(); raw=r.content; p=r.json()
                if p.get('error') or p.get('utc_offset_seconds')!=0:raise ValueError('provider error / timezone')
                data=p['hourly'];times=[datetime.fromisoformat(x).replace(tzinfo=UTC) for x in data['time']]
                if not times or times[0]!=init or any(b-a!=timedelta(hours=1) for a,b in zip(times,times[1:])): raise ValueError('time grid mismatch')
                units=p['hourly_units'];counts={}
                for field in SURFACE:
                    vals=data.get(field,[None]*len(times));assert len(vals)==len(times)
                    counts[field]=int(sum(isinstance(v,(int,float)) and np.isfinite(v) for v in vals))
                if units.get('precipitation')!='mm' or units.get('wind_speed_10m')!='kn' or units.get('temperature_2m')!='°C':raise ValueError('core unit mismatch')
                if min(counts['temperature_2m'],counts['precipitation'],counts['wind_speed_10m'])<24:raise ValueError('incomplete core fields')
                if abs(p['latitude']-WAWP[0])>.25 or abs(p['longitude']-WAWP[1])>.25:raise ValueError('grid location mismatch')
                path=out/f'IFS9_{init:%Y%m%dT%H%M}.json';path.write_bytes(raw)
                info.update(status='accepted',retrieved_at_utc=now(),sha256=digest(raw),bytes=len(raw),counts=counts,units=units,grid=[p['latitude'],p['longitude']],elevation=p.get('elevation'))
                for j,t in enumerate(times):
                    if start<=t<=start+timedelta(hours=15):
                        item=dict(case_day=day,init_utc=init.isoformat(),assumed_available_utc=info['assumed_available_utc'],valid_utc=t.isoformat(),lead_h=(t-init).total_seconds()/3600)
                        for k in SURFACE:item[k]=data.get(k,[None]*len(times))[j]
                        if item['precipitation'] is not None and item['precipitation']<0: item['precipitation']=None
                        rows.append(item)
            except Exception as exc:
                info.update(status='failed',error=f'{type(exc).__name__}: {exc}')
                print(day,init,info['error'],flush=True)
            manifest.append(info);time.sleep(1.3)
    write_json(out/'nwp_manifest.json',manifest)
    if rows:
        with (out/'nwp_hourly.csv').open('w',newline='') as file:
            w=csv.DictWriter(file,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['satellite','nwp']);parser.add_argument('--day',choices=DATES);parser.add_argument('--step',type=int,choices=[10,30,60],default=10);parser.add_argument('--out',type=Path,required=True);a=parser.parse_args()
    if a.mode=='satellite':
        if not a.day:parser.error('--day required')
        satellite(a.day,a.out,a.step)
    else:nwp(a.out)
