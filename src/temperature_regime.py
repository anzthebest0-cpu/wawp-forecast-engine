"""Frozen lead-only comparators for the existing prospective temperature portfolio.

This separate versioned contract isolates the incremental benefit of day/night
conditioning. Rain signals are diagnostic subsets only; no rain-dependent
weights or model switching are fitted or used here.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from src import temperature_shadow as t
from src.uncertainty_shadow import weekly_delta_ci

CONTRACT='wawp-temperature-regime-attribution-v1'
STATUS='research_only_no_promotion'
CONFIG_BYTES=Path(__file__).with_name('temperature_lead_weights.json').read_bytes()
CONFIG_SHA256=hashlib.sha256(CONFIG_BYTES).hexdigest()
CONFIG=json.loads(CONFIG_BYTES)
METHODS=(*t.METHODS,'dual_lead','high_lead')
CONTRASTS={'dual_lead_vs_raw':('dual_raw','dual_lead'),
           'dual_daynight_vs_lead':('dual_lead','dual_daynight'),
           'high_lead_vs_raw':('high_raw','high_lead'),
           'high_daynight_vs_lead':('high_lead','high_daynight')}


def load_fits(config):
    if (config.get('contract')!='wawp-frozen-temperature-lead-weights-v1'
            or config.get('research_artifact_sha256')!=t.CONFIG['research_artifact_sha256']
            or config.get('training_cutoff_utc')!=t.CONFIG['training_cutoff_utc']
            or config.get('fit_method')!=t.CONFIG['fit_method']):
        raise ValueError('invalid frozen temperature lead fit contract')
    cutoff=t.utc(config['training_cutoff_utc']);fits={}
    for f in config['fits']:
        key=(f['group'],f['composition']);w=f['weights']
        if key in fits or key[0] not in t.GROUPS or key[1] not in ('dual','high'):
            raise ValueError('invalid temperature lead fit identity')
        members=t.CORE if key[1]=='dual' else t.HIGH
        if (not f['active'] or not 40<=f['unique']<=f['training_n'] or t.utc(f['last_valid'])>=cutoff
                or set(w)!=set(members) or not all(math.isfinite(x) and x>0 for x in w.values())
                or not math.isclose(sum(w.values()),1.,abs_tol=1e-12)):
            raise ValueError('invalid temperature lead fit support or weights')
        fits[key]=f
    if set(fits)!={(g,c) for g in t.GROUPS for c in ('dual','high')}:
        raise ValueError('incomplete temperature lead fits')
    return fits


FITS=load_fits(CONFIG)


def lead_predictions(values,group):
    if set(values)!=set(t.CORE) or not all(isinstance(x,(int,float)) and not isinstance(x,bool)
            and math.isfinite(x) and -10<=x<=55 for x in values.values()):
        raise ValueError('temperature lead comparison requires complete same-cycle core')
    return {c+'_lead':float(sum(values[m]*w for m,w in FITS[group,c]['weights'].items()))
            for c in ('dual','high')}


def forecast_regime(vote):
    if not isinstance(vote,(float,int)) or isinstance(vote,bool) or not math.isfinite(vote) or not -1e-10<=vote<=1+1e-10:
        raise ValueError('invalid raw forecast rain vote')
    return 'dry_signal' if vote<1e-10 else 'wet_signal' if vote>=.5-1e-10 else 'mixed_signal'


def derive(data):
    """Reference, rather than duplicate, the complete immutable v1 vectors."""
    portfolio=data['temperature_portfolio'];rows=t.raw_pairs(data['rows']);vectors=[]
    if portfolio.get('contract')!=t.CONTRACT or portfolio.get('weights_sha256')!=t.CONFIG_SHA256:
        raise ValueError('temperature regime requires the original frozen portfolio')
    for v in portfolio['vectors']:
        stamp=v['valid_utc'];rain=rows[stamp,'precipitation']['raw_core']
        vectors.append({'valid_utc':stamp,'lead_predictions':lead_predictions(v['member_values'],v['lead_bucket']),
                        'forecast_rain_vote':rain,'forecast_regime':forecast_regime(rain)})
    return {'contract':CONTRACT,'status':STATUS,'lead_weights_sha256':CONFIG_SHA256,
            'daynight_weights_sha256':t.CONFIG_SHA256,'vectors':vectors}


def attach(data):
    data['temperature_regime_attribution']=derive(data)


def retime(data):
    if 'temperature_regime_attribution' in data:attach(data)


def validate(data):
    if 'temperature_regime_attribution' not in data:return
    if 'temperature_portfolio' not in data or data['temperature_regime_attribution']!=derive(data):
        raise ValueError('invalid temperature regime attribution')


def receipt_band(receipt):
    return next(label for limit,label in ((12,'0-12h'),(24,'12-24h'),(48,'24-48h'),(72,'48-72h'),(96,'72-96h')) if receipt<=limit)


def verify(forecasts,obs,now,obs_at):
    groups=collections.defaultdict(list);issued=0;pending=0
    for f in forecasts:
        if 'temperature_regime_attribution' not in f:continue
        base={v['valid_utc']:v for v in f['temperature_portfolio']['vectors']}
        for a in f['temperature_regime_attribution']['vectors']:
            issued+=1;v=base[a['valid_utc']];valid=t.utc(a['valid_utc'])
            y=obs_at(obs,valid,'temperature_2m') if valid<=now else None
            if y is None:pending+=1;continue
            r=obs_at(obs,valid,'precipitation');observed='unknown' if r is None else 'wet' if r>=1 else 'dry'
            pred={**v['predictions'],**a['lead_predictions']}
            case=(valid,y,pred,observed,v['local_period'],a['forecast_regime'])
            for axis,bucket in (('all','all'),('initialization',v['lead_bucket']),('receipt',receipt_band(v['receipt_lead_hours']))):
                for label in ('all','local_'+v['local_period'],'observed_'+observed,'forecast_'+a['forecast_regime']):
                    groups[axis,bucket,label].append(case)
    scores=[]
    for (axis,bucket,regime),cases in sorted(groups.items()):
        errors={m:np.array([p[m]-y for _,y,p,*_ in cases]) for m in METHODS}
        loss={m:abs(e) for m,e in errors.items()};contrasts={}
        for label,(ref,candidate) in CONTRASTS.items():
            delta=loss[ref]-loss[candidate]
            contrasts[label]={'mae_reduction_c':float(delta.mean()),'ci95_week_block':weekly_delta_ci(cases,delta)}
        scores.append({'lead_axis':axis,'lead_bucket':bucket,'regime':regime,'n':len(cases),
                       'distinct_valid_times':len({c[0] for c in cases}),'distinct_days':len({c[0].date() for c in cases}),
                       'MAE':{m:float(x.mean()) for m,x in loss.items()},'bias':{m:float(x.mean()) for m,x in errors.items()},
                       'contrasts':contrasts})
    cases=groups.get(('all','all','all'),[]);days=len({c[0].date() for c in cases});wet=len({c[0] for c in cases if c[3]=='wet'})
    return {'contract':CONTRACT,'status':STATUS,'lead_weights_sha256':CONFIG_SHA256,'daynight_weights_sha256':t.CONFIG_SHA256,
            'issued_vectors':issued,'pending_or_unobserved_vectors':pending,'verified_vectors':len(cases),
            'distinct_verified_days':days,'distinct_wet_valid_times':wet,
            'distinct_day_valid_times':len({c[0] for c in cases if c[4]=='day'}),
            'distinct_night_valid_times':len({c[0] for c in cases if c[4]=='night'}),
            'review_minimum_sample_met':days>=30 and wet>=20,'scores':scores}
