"""Collect real, public native GFS/B13 context; optional authorized AWOS input.

The AWOS proxy is not bypassed: unauthenticated server access is checked once
and an explicit rejection is recorded. Supply a legitimate exported snapshot
with --awos-json for local use. No station archive leaves this program.
"""
import argparse
import bz2
import hashlib
import json
import math
import re
import tempfile
from datetime import timedelta, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import numpy as np
import requests
import eccodes as ec

from scenario_shadow import Ledger, build_scenario, awos_snapshot, satellite_snapshot, stamp, now, utc, write_json
from precursor_nwp_gfs import FIELDS, LAT, LON, YY, XX, BASE, crop, request
from precursor_satellite_nwp_pilot import BUCKET, sat_key, numeric_crop, distance_grid

AWOS_URL='https://wawp-forecast-engine.anzthebest0.workers.dev/awos'
SURFACE={'t2':('TMP','2 m above ground'),'d2':('DPT','2 m above ground'),'u10':('UGRD','10 m above ground'),'v10':('VGRD','10 m above ground')}
ALL={**FIELDS,**SURFACE}
UTC=timezone.utc


def boundary(d):
    base=d.replace(hour=(d.hour//3)*3,minute=0,second=0,microsecond=0)
    return base if base==d else base+timedelta(hours=3)


def latest_cycle(t):
    # Live receipts establish actual availability. Avoid cycles younger than
    # 3h; unlike historical replay, do not force 6h lag when data exist now.
    d=t-timedelta(hours=3)
    return d.replace(hour=12*(d.hour//12),minute=0,second=0,microsecond=0)


def index(text,lead,init):
    rows=[line.split(':') for line in text.splitlines() if line.strip()];selected={}
    for i,r in enumerate(rows[:-1]):
        if len(r)<6 or r[2]!='d='+init.strftime('%Y%m%d%H'):continue
        for name,(var,level) in ALL.items():
            if (r[3],r[4])!=(var,level):continue
            if name=='qpf':
                m=re.fullmatch(r'(\d+)-(\d+) hour acc fcst',r[5]);
                if not m or int(m.group(2))!=lead:continue
                start=int(m.group(1))
                if name in selected and start<=selected[name]['start']:continue
            else:
                if r[5]!=f'{lead} hour fcst':continue
                start=lead
            selected[name]={'first':int(r[1]),'last':int(rows[i+1][1])-1,'start':start,'end':lead,'index_line':':'.join(r)}
    if set(selected)!=set(ALL):raise ValueError('missing native fields '+','.join(sorted(set(ALL)-set(selected))))
    return selected


def surface_crop(raw,init,lead,field,meta):
    g=ec.codes_new_from_message(raw)
    try:
        get=lambda k:ec.codes_get(g,k)
        assert get('dataDate')==int(init.strftime('%Y%m%d')) and get('dataTime')==init.hour*100
        assert get('startStep')==lead and get('endStep')==lead and (get('Ni'),get('Nj'))==(1440,721)
        assert get('latitudeOfFirstGridPointInDegrees')==90 and get('longitudeOfFirstGridPointInDegrees')==0
        assert not get('iScansNegatively') and not get('jScansPositively') and not get('jPointsAreConsecutive') and not get('alternativeRowScanning')
        assert abs(get('iDirectionIncrementInDegrees')-.25)<1e-6 and abs(get('jDirectionIncrementInDegrees')-.25)<1e-6
        a=ec.codes_get_values(g).reshape(721,1440)[np.ix_(YY,XX)].astype('float32');u=get('units');expected='K' if field in ('t2','d2') else 'm s**-1'
        assert u==expected and np.isfinite(a).all() and (180<=a.min()<=a.max()<=340 if expected=='K' else -100<=a.min()<=a.max()<=100)
        return a,{'units':u,'shortName':get('shortName'),'typeOfLevel':get('typeOfLevel'),'level':get('level'),'stepType':get('stepType')}
    finally:ec.codes_release(g)


def fetch_step(session,init,lead):
    url=f'{BASE}/gfs.{init:%Y%m%d}/{init:%H}/atmos/gfs.t{init:%H}z.pgrb2.0p25.f{lead:03d}'
    ix=request(session,url+'.idx');ranges=index(ix.text,lead,init);fields={};manifest={}
    for name,m in ranges.items():
        r=request(session,url,{'Range':f'bytes={m["first"]}-{m["last"]}'})
        if r.status_code!=206 or len(r.content)!=m['last']-m['first']+1 or r.content[:4]!=b'GRIB' or r.content[-4:]!=b'7777':raise ValueError('GRIB range integrity')
        pub=parsedate_to_datetime(r.headers['Last-Modified']);got=now()
        if not init<=pub<=got:raise ValueError('invalid archive publication timestamp')
        dec=crop if name in FIELDS else surface_crop
        fields[name],details=dec(r.content,init,lead,name,m);manifest[name]={**m,**details,'sha256':hashlib.sha256(r.content).hexdigest(),'bytes':len(r.content),'available_proxy_utc':stamp(pub),'received_at_utc':stamp(got)}
    return fields,{'url':url,'lead_h':lead,'index_sha256':hashlib.sha256(ix.content).hexdigest(),'fields':manifest,'available_proxy_utc':max(v['available_proxy_utc'] for v in manifest.values())}


def env_features(d):
    s=(slice(1,4),slice(1,4));sp=d['sp'];valid=sp>=86000;T=d['t850']-273.15;e=np.clip(d['rh850'],0,100)/100*610.94*np.exp(17.625*T/(T+243.04));q=.622*e/(85000-.378*e);u=q*d['u850'];v=q*d['v850'];R=6371000.;dl=np.deg2rad(.25);cos=np.cos(np.deg2rad(LAT));div=((u[1:-1,2:]-u[1:-1,:-2])/(2*dl)+(v[:-2,1:-1]*cos[:-2,None]-v[2:,1:-1]*cos[2:,None])/(2*dl))/(R*cos[1:-1,None]);ok=valid[1:-1,1:-1]&valid[1:-1,:-2]&valid[1:-1,2:]&valid[:-2,1:-1]&valid[2:,1:-1]
    def avg(x):return round(float(np.nanmean(x)),4) if np.isfinite(x).sum()>=5 else None
    u10=float(d['u10'][2,2]);v10=float(d['v10'][2,2]);speed=math.hypot(u10,v10)
    return {'pwat_mm':avg(d['pwat'][s]),'rh700_pct':avg(np.where(sp[s]>=71000,d['rh700'][s],np.nan)),'q850_gkg':avg(np.where(valid[s],q[s]*1e3,np.nan)),'cape_jkg':round(float(d['cape'][s].max()),2),'mfc850_micro':avg(np.where(ok,-div*1e6,np.nan)),'temperature_c':round(float(d['t2'][2,2]-273.15),3),'dewpoint_c':round(float(d['d2'][2,2]-273.15),3),'wind_speed_kt':round(speed*1.943844,3),'wind_direction_deg':round((math.degrees(math.atan2(-u10,-v10))+360)%360,2) if speed>=.25 else None}


def acquire_forecast(out):
    begin=now();candidate=latest_cycle(begin);anchor0=boundary(begin);attempts=[]
    for init in (candidate,candidate-timedelta(hours=12)):
        if begin-init>timedelta(hours=24):raise ValueError('no eligible recent GFS cycle')
        leads=[int((anchor0-init).total_seconds()/3600)+3*k for k in range(6)]
        if min(leads)<3 or max(leads)>39:raise ValueError('unsupported lead window')
        fields={};manifest={}
        try:
            with requests.Session() as s:
                for lead in leads:fields[lead],manifest[lead]=fetch_step(s,init,lead)
            attempts.append({'init_utc':stamp(init),'status':'accepted'});break
        except requests.HTTPError as e:
            if e.response is None or e.response.status_code!=404:raise
            attempts.append({'init_utc':stamp(init),'status':'not_yet_published','http_status':404})
    else:raise ValueError('no complete published GFS cycle')
    got=now();issue=got;anchor=boundary(issue);a=int((anchor-init).total_seconds()/3600);windows=[]
    for lead in range(a+3,a+13,3):
        d=fields[lead];m=manifest[lead];start=m['fields']['qpf']['start'];rain=d['qpf'].astype(float);pub=m['available_proxy_utc']
        if start!=lead-3:
            previous=manifest[lead-3]
            if previous['fields']['qpf']['start']!=start:raise ValueError('QPF interval not differentiable')
            rain=rain-fields[lead-3]['qpf'];pub=max(pub,previous['available_proxy_utc'])
        if rain.min()<-.03:raise ValueError('negative deaccumulated QPF')
        rain=np.maximum(rain,0);center=round(float(rain[2,2]),4);local=round(float(rain[1:4,1:4].max()),4)
        windows.append({'start_utc':stamp(init+timedelta(hours=lead-3)),'end_utc':stamp(init+timedelta(hours=lead)),'native_lead_h':lead,'available_proxy_utc':pub,'qpf_center_mm':center,'qpf_local_max_mm':local,'expected_rain_occurrence':'wet' if center>=.1 else 'dry',**env_features(d)})
    s=build_scenario(issue,init,got,windows,{'collection_started_utc':stamp(begin),'availability':'native archive Last-Modified plus actual collector receipt','cycle_attempts':attempts,'spatial_grid':'5x5 native GFS, 3x3 regional means, center -4.25/121.5','field_manifest':'gfs_manifest.json','raw_crop':'gfs_crops.npz'})
    write_json(out/'gfs_manifest.json',manifest);np.savez_compressed(out/'gfs_crops.npz',data=np.stack([np.stack([fields[l][k] for k in ALL]) for l in leads]),names=np.array(list(ALL)),leads=leads,lat=LAT,lon=LON,init_utc=stamp(init));write_json(out/'issued_scenario.json',s);return s


def acquire_satellite(out):
    t=now();floor=t.replace(minute=10*(t.minute//10),second=0,microsecond=0);base=floor-timedelta(minutes=10)
    lats=np.arange(-2.9,-5.201,-.02);lons=np.arange(120.5,122.501,.02);dist=distance_grid(lats,lons);attempt=[];frames={}
    def retrieve(scan,session,tmp):
        k=sat_key(scan);url=BUCKET+'/'+k;rec={'scan_utc':stamp(scan),'url':url}
        try:
            r=session.get(url,timeout=(10,35));rec['http_status']=r.status_code;r.raise_for_status();b=r.content
            if len(b)>32*1024**2:raise ValueError('segment size')
            p=Path(tmp)/Path(k).name.removesuffix('.bz2');p.write_bytes(bz2.decompress(b))
            try:grid,details=numeric_crop(p,lats,lons)
            finally:p.unlink(missing_ok=True)
            pub=max(parsedate_to_datetime(r.headers['Last-Modified']),datetime.fromisoformat(details['source_end']).replace(tzinfo=UTC));received=now()
            if not scan<=pub<=received:raise ValueError('archive publication time')
            rec.update(status='accepted',available_proxy_utc=stamp(pub),received_at_utc=stamp(received),sha256=hashlib.sha256(b).hexdigest(),bytes=len(b),**details);frames[scan]=(grid,rec)
        except Exception as e:rec.update(status='unavailable',reason=type(e).__name__)
        attempt.append(rec)
    with tempfile.TemporaryDirectory() as tmp,requests.Session() as session:
        for i in range(4):
            s=base-timedelta(minutes=10*i);retrieve(s,session,tmp)
            if s in frames:break
        if frames:
            s=max(frames);retrieve(s-timedelta(minutes=30),session,tmp)
    write_json(out/'satellite_manifest.json',attempt)
    if not frames:return None
    s=max(frames);a,r=frames[s];received=now();cold=(a<235)&np.isfinite(a);v=a[dist<=50];prev=s-timedelta(minutes=30);cool=None
    if prev in frames:
        delta=(a-frames[prev][0])[dist<=50]
        if np.isfinite(delta).mean()>=.95:cool=float(np.nanpercentile(delta,10))
    if received-s>timedelta(minutes=45):return None
    q={'source':'Himawari AHI B13','station':'WAWP','scan_utc':stamp(s),'available_proxy_utc':r['available_proxy_utc'],'received_at_utc':stamp(received),'min_bt25_K':float(np.nanmin(a[dist<=25])),'cold_fraction50':float(np.mean(v[np.isfinite(v)]<235)),'cold_distance100_km':min(100.,float(dist[cold].min())) if cold.any() else 100.,'bt_cooling30_p10_K':cool}
    np.savez_compressed(out/'satellite_crops.npz',brightness_temperature=np.stack([frames[z][0] for z in sorted(frames)]),lat=lats,lon=lons,scan_utc=np.array([stamp(z) for z in sorted(frames)]));return q


def get_awos(path):
    if path:
        try:return awos_snapshot(json.loads(Path(path).read_text()),now()),{'status':'accepted','method':'authorized local input'}
        except Exception as e:return None,{'status':'unavailable','method':'authorized local input','reason':type(e).__name__}
    try:
        # No spoofed Origin, credentials, redirect, or alternate upstream route.
        r=requests.get(AWOS_URL,timeout=(7,12),allow_redirects=False,headers={'Accept':'application/json'})
        if r.status_code!=200:return None,{'status':'unavailable','http_status':r.status_code,'reason':'server access not granted or source unavailable; authorized input required'}
        return awos_snapshot(r.json(),now()),{'status':'accepted','method':'normal server GET'}
    except Exception as e:return None,{'status':'unavailable','reason':type(e).__name__}


def main():
    p=argparse.ArgumentParser();p.add_argument('--db',default='scenario_shadow.db');p.add_argument('--out',required=True);p.add_argument('--awos-json');g=p.add_mutually_exclusive_group();g.add_argument('--observe-only',action='store_true');g.add_argument('--issue-only',action='store_true');a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('Capture directory must be empty; use a new timestamped directory to preserve provenance.')
    ledger=Ledger(a.db)
    status={'research_only':True,'started_at_utc':stamp(now()),'warning_or_probability_generated':False}
    if not a.observe_only:
        try:s=acquire_forecast(out);ledger.issue(s);status['forecast']={'status':'issued','scenario_id':s['scenario_id'],'issued_at_utc':s['issued_at_utc']}
        except Exception as e:status['forecast']={'status':'unavailable','reason':str(e)[:200]}
    if not a.issue_only:
        awos,st=get_awos(a.awos_json);status['awos']=st
        if awos:ledger.observe('awos',awos);write_json(out/'awos_context.json',awos)
        try:
            sat=acquire_satellite(out)
            if sat:
                sat=satellite_snapshot(sat,now());ledger.observe('satellite',sat);write_json(out/'satellite_context.json',sat);status['satellite']={'status':'accepted','scan_utc':sat['scan_utc']}
            else:status['satellite']={'status':'unavailable','reason':'no fresh valid B13 crop'}
        except Exception as e:status['satellite']={'status':'unavailable','reason':str(e)[:200]}
    t=now();assessments=[]
    for r in ledger.db.execute('SELECT id FROM scenario WHERE issued<=? AND issued>=? ORDER BY issued',(stamp(t),stamp(t-timedelta(days=7)))):
        assessments.append(ledger.assess(r[0],t))
    write_json(out/'assessments.json',assessments);write_json(out/'paired_summary.json',ledger.paired_summary(t));status['finished_at_utc']=stamp(t);write_json(out/'capture_status.json',status);print(json.dumps(status,indent=2))
    if not a.observe_only and status['forecast']['status']!='issued':raise SystemExit(2)


if __name__=='__main__':main()
