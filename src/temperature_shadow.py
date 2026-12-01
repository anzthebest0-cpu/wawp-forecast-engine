"""Frozen, research-only temperature ensemble portfolio (April–May 2026 fits).

This contract is immutable. Never update weights in-place or rewrite archived
forecasts. A later experiment should use a separate contract and coefficient
file. Input members come from the same original cycle as the raw baseline.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

CONTRACT = 'wawp-temperature-portfolio-v1'
CORE = ('CMA_GRAPES_GLOBAL','ECMWF_HRES','ECMWF_IFS_9KM','GFS_GLOBAL',
        'ICON_SEAMLESS','METEOFRANCE_ARPEGE_WORLD','UKMO_GLOBAL_10KM')
HIGH = tuple(m for m in CORE if m != 'ECMWF_HRES')
GROUPS = {'12-24h':(18,24),'30-48h':(30,36,42,48),
          '54-72h':(54,60,66,72),'78-96h':(78,84,90,96)}
METHODS = ('dual_raw','high_raw','dual_daynight','high_daynight','dual_daynight_transfer_high')
CONFIG_BYTES = Path(__file__).with_name('temperature_shadow_weights.json').read_bytes()
CONFIG_SHA256 = hashlib.sha256(CONFIG_BYTES).hexdigest()
CONFIG = json.loads(CONFIG_BYTES)


def utc(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None or t.utcoffset() != timedelta(0):
        raise ValueError('temperature portfolio requires explicit UTC')
    return t.astimezone(timezone.utc)


def load_fits(config):
    if config.get('contract') != 'wawp-frozen-temperature-weights-v1':
        raise ValueError('unknown frozen temperature fit contract')
    cutoff = utc(config['training_cutoff_utc'])
    fits = {}
    for f in config['fits']:
        key = (f['group'],f['period'],f['composition'])
        if key in fits or key[0] not in GROUPS or key[1] not in ('day','night') or key[2] not in ('dual','high'):
            raise ValueError('invalid frozen temperature fit identity')
        members = CORE if key[2] == 'dual' else HIGH
        w = f['weights']
        if (not f['active'] or f['training_n'] < f['unique'] or f['unique'] < 40
                or utc(f['last_valid']) >= cutoff or set(w) != set(members)
                or not all(math.isfinite(x) and x > 0 for x in w.values())
                or not math.isclose(sum(w.values()),1,abs_tol=1e-12)):
            raise ValueError('invalid frozen temperature fit')
        fits[key] = f
    if len(fits) != 16:
        raise ValueError('incomplete frozen temperature fits')
    return fits


FITS = load_fits(CONFIG)


def local_period(valid):
    return 'day' if 7 <= (valid.hour+8)%24 <= 18 else 'night'


def predictions(values,group,period):
    if set(values) != set(CORE) or not all(
            isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) and -10 <= v <= 55 for v in values.values()):
        raise ValueError('temperature portfolio requires complete seven-core member values')
    d = FITS[group,period,'dual']['weights']
    h = FITS[group,period,'high']['weights']
    transfer = dict(d)
    transfer['ECMWF_IFS_9KM'] += transfer.pop('ECMWF_HRES')
    dot = lambda w: float(sum(values[m]*v for m,v in w.items()))
    prior = {m:(.5 if m in ('ECMWF_HRES','ECMWF_IFS_9KM') else 1)/6 for m in CORE}
    return {'dual_raw':dot(prior),'high_raw':dot(dict.fromkeys(HIGH,1/6)),
            'dual_daynight':dot(d),'high_daynight':dot(h),
            'dual_daynight_transfer_high':dot(transfer)}


def raw_pairs(rows):
    return {(r['valid_utc'],r['parameter']):r for r in rows if r['candidate']=='raw_core'}


def make_vector(row,values):
    valid = utc(row['valid_utc']);group = row['lead_bucket'];period = local_period(valid)
    if row['lead_hours'] not in GROUPS.get(group,()):
        raise ValueError('outside frozen temperature common grid')
    pred = predictions(values,group,period)
    if not math.isclose(pred['dual_raw'],row['raw_core'],abs_tol=1e-10):
        raise ValueError('temperature raw baseline mismatch')
    pred['dual_raw'] = row['raw_core']
    return {'valid_utc':row['valid_utc'],'lead_hours':row['lead_hours'],
            'lead_bucket':group,'receipt_lead_hours':row['receipt_lead_hours'],
            'local_period':period,'member_values':dict(values),'predictions':pred}


def build(data, current, init, issued, forecast_at, fresh_temperature):
    rows = raw_pairs(data['rows']);vectors=[]
    if fresh_temperature and init >= utc(CONFIG['training_cutoff_utc']):
        for (valid,param),row in rows.items():
            if param!='temperature_2m' or (valid,'precipitation') not in rows:
                continue
            if utc(valid)-timedelta(hours=6)<issued:
                continue
            if row['lead_hours'] not in GROUPS.get(row['lead_bucket'],()):
                continue
            values={m:forecast_at(current,m,init,row['lead_hours'],'temperature_2m') for m in CORE}
            if None in values.values():
                continue
            vectors.append(make_vector(row,values))
    return {'contract':CONTRACT,'weights_sha256':CONFIG_SHA256,
            'status':'research_only_no_promotion','vectors':vectors}


def retime(data):
    """After final serialization-time filtering, retain only still-eligible rows."""
    if 'temperature_portfolio' not in data:
        return
    rows=raw_pairs(data['rows']);portfolio=data['temperature_portfolio']
    portfolio['vectors']=[make_vector(rows[v['valid_utc'],'temperature_2m'],v['member_values'])
                          for v in portfolio['vectors']
                          if (v['valid_utc'],'temperature_2m') in rows and (v['valid_utc'],'precipitation') in rows]


def validate(data):
    if 'temperature_portfolio' not in data:
        return  # old immutable forecasts remain valid
    p=data['temperature_portfolio']
    if p.get('contract')!=CONTRACT or p.get('weights_sha256')!=CONFIG_SHA256 or p.get('status')!='research_only_no_promotion':
        raise ValueError('invalid temperature portfolio integrity contract')
    rows=raw_pairs(data['rows']);issue=utc(data['issued_at_utc']);init=utc(data['initialization_utc']);seen=set()
    for v in p['vectors']:
        t=v['valid_utc'];r=rows.get((t,'temperature_2m'))
        if (t in seen or r is None or (t,'precipitation') not in rows
                or utc(t)-timedelta(hours=6)<issue or init<utc(CONFIG['training_cutoff_utc'])
                or not data['awos_freshness_gate_passed']
                or not set(CORE)<=set(data['source_models'])
                or v!=make_vector(r,v['member_values'])):
            raise ValueError('invalid temperature portfolio vector')
        seen.add(t)


def verify(forecasts,obs,now,obs_at):
    groups=collections.defaultdict(list);issued=0;pending=0
    for f in forecasts:
        for v in f.get('temperature_portfolio',{}).get('vectors',[]):
            issued+=1;t=utc(v['valid_utc'])
            y=obs_at(obs,t,'temperature_2m') if t<=now else None
            if y is None:
                pending+=1;continue
            rain=obs_at(obs,t,'precipitation')
            regime='unknown' if rain is None else 'wet' if rain>=1 else 'dry'
            for band in ('all',v['lead_bucket']):
                for label in ('all','local_'+v['local_period'],'observed_'+regime):
                    groups[band,label].append((t,y,v,regime))
    scores=[]
    for (band,regime),cases in sorted(groups.items()):
        mae={m:float(np.mean([abs(v['predictions'][m]-y) for _,y,v,_ in cases])) for m in METHODS}
        bias={m:float(np.mean([v['predictions'][m]-y for _,y,v,_ in cases])) for m in METHODS}
        scores.append({'lead_bucket':band,'regime':regime,'n':len(cases),
                       'distinct_valid_times':len({t for t,*_ in cases}),'distinct_days':len({t.date() for t,*_ in cases}),
                       'MAE':mae,'bias':bias})
    all_cases=groups.get(('all','all'),[])
    days=len({t.date() for t,*_ in all_cases});wet=len({t for t,_,_,r in all_cases if r=='wet'})
    return {'contract':CONTRACT,'status':'research_only_no_promotion','weights_sha256':CONFIG_SHA256,
            'issued_vectors':issued,'pending_or_unobserved_vectors':pending,'verified_vectors':len(all_cases),
            'distinct_verified_days':days,'distinct_wet_valid_times':wet,
            'review_minimum_sample_met':days>=30 and wet>=20,'scores':scores}
