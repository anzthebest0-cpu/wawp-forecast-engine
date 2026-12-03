"""Native 0.25-degree GFS archive: bounded public GRIB2 range extraction.

Each file is a fixed forecast vintage. Preserve 5x5 crops, byte hashes,
units, accumulation windows, and per-file missingness. No observation labels.
"""
import argparse
import hashlib
import json
import re
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
import time
import numpy as np
import requests
import eccodes as ec

UTC=timezone.utc
BASE='https://noaa-gfs-bdp-pds.s3.amazonaws.com'
FIELDS={'rh700':('RH','700 mb'),'t850':('TMP','850 mb'),'rh850':('RH','850 mb'),'u850':('UGRD','850 mb'),'v850':('VGRD','850 mb'),'sp':('PRES','surface'),'qpf':('APCP','surface'),'cape':('CAPE','surface'),'pwat':('PWAT','entire atmosphere (considered as a single layer)')}
LAT=np.arange(-3.75,-4.751,-.25);LON=np.arange(121,122.001,.25)
YY=np.rint((90-LAT)/.25).astype(int);XX=np.rint(LON/.25).astype(int)
LEADS=[9,12,15,18,21,24];NAMES=list(FIELDS)


def request(s,url,headers=None):
    for n in range(3):
        try:
            r=s.get(url,headers=headers,timeout=(12,60));r.raise_for_status();return r
        except requests.RequestException as exc:
            if n==2 or (getattr(exc,'response',None) is not None and exc.response.status_code in (403,404)):raise
            time.sleep(1+n)


def parse_index(text,lead,init):
    rows=[l.split(':') for l in text.splitlines() if l.strip()];selected={}
    for i,r in enumerate(rows[:-1]):
        if len(r)<6 or r[2]!='d='+init.strftime('%Y%m%d%H'):continue
        for name,(var,level) in FIELDS.items():
            if r[3]!=var or r[4]!=level:continue
            if name=='qpf':
                m=re.fullmatch(r'(\d+)-(\d+) hour acc fcst',r[5]);
                if not m or int(m.group(2))!=lead:continue
                start=int(m.group(1))
                if name in selected and start<=selected[name]['start']:continue
            else:
                if r[5]!=f'{lead} hour fcst':continue
                start=lead
            selected[name]={'first':int(r[1]),'last':int(rows[i+1][1])-1,'start':start,'end':lead,'index_line':':'.join(r)}
    if set(selected)!=set(FIELDS):raise ValueError('missing fields '+str(set(FIELDS)-set(selected)))
    return selected


def crop(msg,init,lead,field,meta):
    gid=ec.codes_new_from_message(msg)
    try:
        get=lambda k:ec.codes_get(gid,k)
        assert get('dataDate')==int(init.strftime('%Y%m%d')) and get('dataTime')==int(init.strftime('%H'))*100, 'initialization mismatch'
        assert get('endStep')==lead and get('startStep')==meta['start'], 'forecast interval mismatch'
        assert (get('Ni'),get('Nj'))==(1440,721), 'grid mismatch'
        assert get('latitudeOfFirstGridPointInDegrees')==90 and get('longitudeOfFirstGridPointInDegrees')==0
        assert not get('iScansNegatively') and not get('jScansPositively') and not get('jPointsAreConsecutive') and not get('alternativeRowScanning')
        assert abs(get('iDirectionIncrementInDegrees')-.25)<1e-6 and abs(get('jDirectionIncrementInDegrees')-.25)<1e-6
        grid=ec.codes_get_values(gid).reshape(721,1440)[np.ix_(YY,XX)].astype('float32')
        assert np.isfinite(grid).all() and not (np.abs(grid)>1e8).any()
        u=get('units');lo,hi={'rh700':(0,120),'rh850':(0,120),'t850':(180,330),'u850':(-100,100),'v850':(-100,100),'sp':(50000,110000),'qpf':(-.01,500),'cape':(-.01,10000),'pwat':(0,100)}[field]
        assert grid.min()>=lo and grid.max()<=hi,(field,grid.min(),grid.max(),u)
        # Explicit units sanity checks; GRIB ecCodes units can use ** notation.
        canonical={'rh700':'%','rh850':'%','t850':'K','u850':'m s**-1','v850':'m s**-1','sp':'Pa','qpf':'kg m**-2','cape':'J kg**-1','pwat':'kg m**-2'}
        assert u.replace('^','**')==canonical[field],(field,u)
        return grid,{'shortName':get('shortName'),'units':u,'level':get('level'),'typeOfLevel':get('typeOfLevel'),'stepType':get('stepType')}
    finally:ec.codes_release(gid)


def cycle(task):
    init=datetime.fromisoformat(task).astimezone(UTC);arr=[];info=[]
    with requests.Session() as s:
        for lead in LEADS:
            url=f'{BASE}/gfs.{init:%Y%m%d}/{init:%H}/atmos/gfs.t{init:%H}z.pgrb2.0p25.f{lead:03d}'
            rec={'init_utc':task,'lead_h':lead,'valid_utc':(init+timedelta(hours=lead)).isoformat(),'url':url,'fields':{}};a=np.full((len(NAMES),5,5),np.nan,dtype=np.float32)
            try:
                ix=request(s,url+'.idx');ranges=parse_index(ix.text,lead,init);rec['index_sha256']=hashlib.sha256(ix.content).hexdigest()
                for i,name in enumerate(NAMES):
                    m=ranges[name];r=request(s,url,{'Range':f'bytes={m["first"]}-{m["last"]}'})
                    assert r.status_code==206 and len(r.content)==m['last']-m['first']+1 and r.content[:4]==b'GRIB' and r.content[-4:]==b'7777'
                    a[i],details=crop(r.content,init,lead,name,m);rec['fields'][name]={**m,**details,'sha256':hashlib.sha256(r.content).hexdigest(),'bytes':len(r.content),'last_modified':r.headers.get('Last-Modified')}
                rec['status']='accepted'
            except Exception as e:
                rec['status']='failed';rec['error']=repr(e);a[:]=np.nan;print(task,lead,repr(e),flush=True)
            info.append(rec);arr.append(a)
    print(task,'accepted',sum(r['status']=='accepted' for r in info),'/',len(LEADS),flush=True)
    return np.stack(arr),info


def main():
    p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--days',type=int,required=True);p.add_argument('--out',default='out');p.add_argument('--workers',type=int,default=4);a=p.parse_args();assert 1<=a.days<=16 and 1<=a.workers<=4
    start=datetime.fromisoformat(a.start).replace(tzinfo=UTC);dates=[(start+timedelta(days=d,hours=h)).isoformat() for d in range(a.days) for h in (0,12)]
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(max_workers=a.workers) as executor:results=list(executor.map(cycle,dates))
    arrays=np.stack([r[0] for r in results]);manifest=[v for r in results for v in r[1]]
    np.savez_compressed(out/'gfs_crops.npz',data=arrays,init_utc=np.array(dates),leads=np.array(LEADS),names=np.array(NAMES),lat=LAT,lon=LON)
    (out/'manifest.json').write_text(json.dumps({'start':a.start,'days':a.days,'fields':NAMES,'records':manifest},indent=2));n=sum(r['status']=='accepted' for r in manifest);print('TOTAL',n,'/',len(manifest),flush=True)
    if n<.95*len(manifest):raise RuntimeError('block coverage below 95%')


if __name__=='__main__':main()
