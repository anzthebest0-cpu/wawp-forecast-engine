"""Fixed calendar-block retrieval; calibrated B13 at :00/:30, no event labels."""
import argparse
import bz2
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import tempfile

import numpy as np
import requests
from precursor_satellite_nwp_pilot import UTC, BUCKET, sat_key, numeric_crop, digest, now, write_json


def day(task):
    daystr, out = task
    t0 = datetime.fromisoformat(daystr).replace(tzinfo=UTC)
    out = Path(out)/daystr
    out.mkdir(parents=True, exist_ok=True)
    lats=np.arange(-2.9,-5.201,-.02);lons=np.arange(120.5,122.501,.02)
    times=[t0+timedelta(minutes=m) for m in range(0,1440,30)]
    manifest=[]; arrays=[]
    with tempfile.TemporaryDirectory() as temp, requests.Session() as session:
        for t in times:
            key=sat_key(t);url=BUCKET+'/'+key
            info={'scan_nominal_utc':t.isoformat(),'url':url,'platform':'H09'}
            bt=np.full((len(lats),len(lons)),np.nan,dtype=np.float32)
            try:
                r=session.get(url,timeout=(10,50));info['http_status']=r.status_code
                if r.status_code>=500:
                    r=session.get(url,timeout=(10,50));info['http_status']=r.status_code
                r.raise_for_status();raw=r.content
                if len(raw)>32*1024**2:raise ValueError('unexpected segment size')
                info.update(downloaded_at_utc=now(),bytes=len(raw),sha256=digest(raw),last_modified=r.headers.get('Last-Modified'))
                p=Path(temp)/Path(key).name.removesuffix('.bz2');p.write_bytes(bz2.decompress(raw))
                try:bt,detail=numeric_crop(p,lats,lons)
                finally:p.unlink(missing_ok=True)
                info.update(detail,status='accepted',coverage=float(np.isfinite(bt).mean()))
            except Exception as exc:
                bt[:]=np.nan;info.update(status='failed',error=f'{type(exc).__name__}: {exc}');print(t,info['error'],flush=True)
            manifest.append(info);arrays.append(bt)
    accepted=sum(x['status']=='accepted' for x in manifest)
    write_json(out/'satellite_manifest.json',{'day':daystr,'requested':48,'accepted':accepted,'frames':manifest})
    np.savez_compressed(out/'B13_crop_K.npz',brightness_temperature=np.stack(arrays),lat=lats,lon=lons,scan_nominal_utc=np.array([m['scan_nominal_utc'] for m in manifest]))
    print(daystr,accepted,'/48 accepted',flush=True)
    return accepted


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--start',required=True);p.add_argument('--days',type=int,default=7);p.add_argument('--workers',type=int,default=3);p.add_argument('--out',required=True);a=p.parse_args()
    start=datetime.fromisoformat(a.start)
    assert 1<=a.days<=7 and 1<=a.workers<=3
    tasks=[((start+timedelta(days=i)).date().isoformat(),a.out) for i in range(a.days)]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        counts=list(pool.map(day,tasks))
    print('TOTAL',sum(counts),'/',48*a.days,flush=True)
    if sum(counts)<.9*48*a.days:raise RuntimeError('block coverage below 90%')
