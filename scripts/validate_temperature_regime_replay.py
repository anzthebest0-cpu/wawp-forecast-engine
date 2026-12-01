"""Read both pinned private temperature experiments to reproduce frozen predictions.

Usage: PYTHONPATH=. python scripts/validate_temperature_regime_replay.py
       <combined-temperature.zip> <regime-selection.zip>
No external writes, provider requests, or publication of station observations.
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import pandas as pd

from src import temperature_regime as r, temperature_shadow as t

REGIME_SHA256='42822992bddf8b34b5039f3050bbb4240032b5c4bc2822171e9cd0fdd07c4ef8'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('combined',type=Path);p.add_argument('regime',type=Path);a=p.parse_args()
    if hashlib.sha256(a.combined.read_bytes()).hexdigest()!=r.CONFIG['research_artifact_sha256'] or hashlib.sha256(a.regime.read_bytes()).hexdigest()!=REGIME_SHA256:
        raise ValueError('unexpected historical experiment identity')
    with zipfile.ZipFile(a.combined) as z:
        data=pd.read_csv(z.open('holdout.csv.gz'),compression='gzip')
        fits=json.loads(z.read('results.json'))['fits']
    selected=[f for f in fits if f['grid']=='primary' and f['split']=='jun_aug']
    assert len(selected)==24
    for f in selected:
        ref=r.FITS[f['group'],f['composition']] if f['period']=='lead' else t.FITS[f['group'],f['period'],f['composition']]
        assert all(ref[k]==f[k] for k in ('group','composition','active','training_n','unique','last_valid','weights'))
    with zipfile.ZipFile(a.regime) as z:
        original=json.loads(z.read('results.json'))['static_fits']
    original=[f for f in original if f['parameter']=='temperature_2m' and f['split']=='early_jun_aug' and f['condition'] in ('lead','local_period:day','local_period:night')]
    assert len(original)==12
    for f in original:
        ref=r.FITS[f['group'],'dual'] if f['condition']=='lead' else t.FITS[f['group'],f['condition'].split(':')[1],'dual']
        assert ref['weights']==f['weights']
    data=data[(data.grid=='primary')&data.split.isin(('jun_aug','sep_oct_frozen','nov_frozen'))]
    assert not data.duplicated(['init','valid']).any()
    maxerr=0.;count=0
    for _,row in data.iterrows():
        values={m:float(row[m]) for m in t.CORE}
        predicted={**t.predictions(values,row.group,row.period),**r.lead_predictions(values,row.group)}
        for method,value in predicted.items():
            maxerr=max(maxerr,abs(value-row[method]));count+=1
    assert len(data)==4414 and count==7*len(data) and maxerr<=1e-9
    print(json.dumps({'status':'reproduced_frozen_historical_predictions_not_new_skill','matched_cases':len(data),
                      'method_predictions':count,'frozen_fit_records':len(selected),'original_regime_dual_fits_matched':len(original),
                      'max_absolute_difference_c':maxerr,'mismatches_above_1e-9':0}))


if __name__=='__main__':main()
