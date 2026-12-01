"""Read the pinned private historical experiment; compare endpoints, not observations.

Usage: PYTHONPATH=. python scripts/validate_uncertainty_replay.py <experiment.zip>
The ZIP is not included in the repository. No external writes or provider requests.
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import pandas as pd

from src import uncertainty_shadow as u


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);args=p.parse_args()
    if hashlib.sha256(args.archive.read_bytes()).hexdigest()!=u.EVIDENCE_SHA256:
        raise ValueError('unexpected experiment archive identity')
    with zipfile.ZipFile(args.archive) as z:
        df=pd.read_csv(z.open('continuous_holdout.csv.gz'),compression='gzip')
        result=json.loads(z.read('results.json'))
    for f in result['interval_fits']:
        if f['split']=='early_jun_aug' and f['parameter'] in u.PARAMS:
            assert u.FIXED[f['parameter']][f['group']]==tuple(f['fixed_radius'][str(x)] for x in u.LEVELS.values())
    df['init']=pd.to_datetime(df.init,utc=True);df['valid']=pd.to_datetime(df.valid,utc=True)
    df=df[(df.split=='early_jun_aug')&df.parameter.isin(u.PARAMS)]
    # July 5 onward has an entire preceding 30-day window plus maximum lead
    # within the saved Jun–Aug holdout; earlier rows lack development outcomes.
    count=0;maxerr=0.;groups=set()
    for (param,group),q in df.groupby(['parameter','group']):
        for init,b in q[q.init>=pd.Timestamp('2026-07-05',tz='UTC')].groupby('init'):
            hist=q[(q.valid<init)&(q.valid>=init-pd.Timedelta(days=30))]
            assert (b.rolling_n==len(hist)).all() and hist.valid.nunique()>=40 and hist.valid.dt.date.nunique()>=15
            levels=u.quantile_levels((hist.actual-hist.center).to_numpy());groups.add((param,group))
            for _,row in b.iterrows():
                for index,label in enumerate(u.LEVELS):
                    a=levels[label];r=a['symmetric_radius'];f=u.FIXED[param][group][index]
                    calc=(u.bounds(param,row.center,a['signed_lower'],a['signed_upper'])+
                          u.bounds(param,row.center,-r,r)+u.bounds(param,row.center,-f,f))
                    ref=[row[f'{name}_{side}_{label}'] for name in ('signed','rolling','fixed') for side in ('low','high')]
                    maxerr=max(maxerr,max(abs(x-y) for x,y in zip(calc,ref)));count+=1
    assert groups=={(p,g) for p in u.PARAMS for g in u.GROUPS} and count>0 and maxerr<=1e-9
    print(json.dumps({'status':'reproduced_historical_endpoints_not_new_skill','parameter_level_pairs':count,
                      'endpoints_tested':count*6,'max_absolute_endpoint_difference':maxerr,
                      'mismatches_above_1e-9':0}))


if __name__=='__main__':main()
