"""Prospective raw-core QFF and sustained wind prediction-interval research.

The 25 November 2026 replay supplies the predeclared methods and fixed
April–May radii. Never reinterpret these as corrected-forecast intervals,
probabilities of aviation hazards, or operational guidance.
"""
from __future__ import annotations

import collections
import math
from datetime import datetime, timedelta, timezone

import numpy as np

CONTRACT = 'wawp-raw-uncertainty-v1'
STATUS = 'research_only_no_promotion'
CORE = ('CMA_GRAPES_GLOBAL','ECMWF_HRES','ECMWF_IFS_9KM','GFS_GLOBAL',
        'ICON_SEAMLESS','METEOFRANCE_ARPEGE_WORLD','UKMO_GLOBAL_10KM')
GROUPS = {'12-24h':(12,18,24),'30-48h':(30,36,42,48),
          '54-72h':(54,60,66,72),'78-96h':(78,84,90,96)}
PARAMS = {'pressure_msl':(850,1100),'wind_speed_10m':(0,150)}
LEVELS = {'80':.8,'90':.9}
METHODS = ('member_range','fixed_empirical','rolling30_empirical','rolling30_signed')
FIXED_CUTOFF = datetime(2026,6,1,tzinfo=timezone.utc)
# Exact early_jun_aug development radii from the archived confidence experiment.
EVIDENCE_SHA256 = '7ae13bb659181c77227c377e3b1c7207e8b1a905e98e910c99414b757a001edc'
FIXED = {
    'pressure_msl':dict(zip(GROUPS,((.7333333333333485,.8749999999998863),
        (.783333333333303,.9166666666666288),(.8083333333332803,1.033333333333303),
        (.8583333333334622,1.1083333333333485)))),
    'wind_speed_10m':dict(zip(GROUPS,((2.6500000000000004,3.3),
        (2.583333333333333,3.1500000000000004),(2.7,3.1916666666666664),
        (2.7,3.3249999999999993)))),
}


def utc(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None or t.utcoffset()!=timedelta(0):
        raise ValueError('explicit UTC required for uncertainty research')
    return t.astimezone(timezone.utc)


def numeric(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def valid_value(x,p):
    return numeric(x) and PARAMS[p][0]<=x<=PARAMS[p][1]


def center(values):
    # Same family weighting and member order as the raw-core baseline.
    w=np.array([.5 if m in ('ECMWF_HRES','ECMWF_IFS_9KM') else 1. for m in CORE])
    return float(np.dot(values,w/w.sum()))


def quantile_levels(residual):
    residual=np.asarray(residual,dtype=float)
    if not len(residual) or not np.isfinite(residual).all():raise ValueError('invalid residual sample')
    return {label:{'signed_lower':float(np.quantile(residual,(1-level)/2,method='lower')),
                   'signed_upper':float(np.quantile(residual,(1+level)/2,method='higher')),
                   'symmetric_radius':float(np.quantile(abs(residual),level,method='higher'))}
            for label,level in LEVELS.items()}


def fit(p,group,cases,init,latest):
    """Exact replay quantile rules; use only previous 30-day outcomes."""
    if p not in PARAMS or group not in GROUPS or latest is None:
        return None
    lower=init-timedelta(days=30)
    if any(not lower<=t<init or not valid_value(y,p) or len(x)!=len(CORE)
           or not all(valid_value(v,p) for v in x) for t,y,x in cases):
        raise ValueError('invalid or future uncertainty training case')
    times={t for t,_,_ in cases};days={t.date() for t in times}
    if len(times)<40 or len(days)<15:
        return None
    if latest<max(times) or latest>=init:
        raise ValueError('invalid latest uncertainty observation')
    residual=np.array([y-center(x) for _,y,x in cases])
    return {'parameter':p,'lead_bucket':group,'window_days':30,'training_n':len(cases),
            'distinct_valid_times':len(times),'distinct_days':len(days),
            'first_valid_utc':min(times).isoformat(),'last_valid_utc':max(times).isoformat(),
            'latest_observed_utc':latest.isoformat(),'levels':quantile_levels(residual)}


def bounds(p,mu,low,high):
    if p=='wind_speed_10m':return [max(0.,mu+low),max(0.,mu+high)]
    return [mu+low,mu+high]


def raw_rows(data):
    return {(r['parameter'],r['valid_utc']):r for r in data['rows'] if r['candidate']=='raw_core'}


def make_vector(row,values,f,rain_row=None):
    p=row['parameter'];group=row['lead_bucket'];mu=row['raw_core']
    if (p,group)!=(f['parameter'],f['lead_bucket']) or row['lead_hours'] not in GROUPS[group]:
        raise ValueError('uncertainty forecast/fit identity mismatch')
    if set(values)!=set(CORE) or not all(valid_value(v,p) for v in values.values()):
        raise ValueError('uncertainty requires complete core member values')
    if not math.isclose(center([values[m] for m in CORE]),mu,abs_tol=1e-10,rel_tol=0):
        raise ValueError('uncertainty raw baseline mismatch')
    intervals={}
    for index,label in enumerate(LEVELS):
        r=FIXED[p][group][index];q=f['levels'][label];s=q['symmetric_radius']
        intervals[label]={'fixed_empirical':bounds(p,mu,-r,r),
                          'rolling30_empirical':bounds(p,mu,-s,s),
                          'rolling30_signed':bounds(p,mu,q['signed_lower'],q['signed_upper'])}
    return {'parameter':p,'valid_utc':row['valid_utc'],'lead_hours':row['lead_hours'],
            'lead_bucket':group,'receipt_lead_hours':row['receipt_lead_hours'],
            'raw_core':mu,'member_values':dict(values),'member_range':[min(values.values()),max(values.values())],
            'forecast_rain_vote':None if rain_row is None else rain_row['raw_core'],'intervals':intervals}


def build(data,current,history,obs,init,issued,forecast_at,training_cases,obs_at):
    if any(v[2]>issued for v in history.values()):raise ValueError('future receipt in uncertainty training history')
    latest={p:max((t for t in obs if t<init and obs_at(obs,t,p) is not None),default=None) for p in PARAMS}
    rows=raw_rows(data);fits={};vectors=[];withheld=collections.Counter()
    for p in PARAMS:
        missing=sum((p,(init+timedelta(hours=lead)).isoformat()) not in rows
                    for leads in GROUPS.values() for lead in leads if init+timedelta(hours=lead)>issued)
        if missing:withheld[f'{p}:raw_core_unavailable']=missing
    if init>=FIXED_CUTOFF and data['awos_freshness_gate_passed']:
        for (p,t),row in rows.items():
            if p not in PARAMS:continue
            recent=latest[p];group=row['lead_bucket'];key=(p,group)
            if recent is None or issued-recent>timedelta(hours=48):
                withheld[f'{p}:stale_target_observation']+=1;continue
            if key not in fits:
                cases=training_cases(history,obs,CORE,p,group,init,30)
                fits[key]=fit(p,group,cases,init,recent)
            f=fits[key]
            if f is None:
                withheld[f'{p}:insufficient_rolling_history']+=1;continue
            values={m:forecast_at(current,m,init,row['lead_hours'],p) for m in CORE}
            if None in values.values():
                withheld[f'{p}:core_missing']+=1;continue
            vectors.append(make_vector(row,values,f,rows.get(('precipitation',t))))
    else:
        for p in PARAMS:
            n=sum(k[0]==p for k in rows)
            if n:withheld[f'{p}:stale_or_predevelopment']+=n
    used={(v['parameter'],v['lead_bucket']) for v in vectors}
    return {'contract':CONTRACT,'status':STATUS,'fixed_evidence_sha256':EVIDENCE_SHA256,
            'fits':[fits[k] for k in sorted(used)],'vectors':vectors,'withheld':dict(withheld)}


def retime(data):
    """Keep only future targets and still-fresh fits at final issuance."""
    if 'uncertainty_portfolio' not in data:return
    p=data['uncertainty_portfolio'];rows=raw_rows(data);issue=utc(data['issued_at_utc'])
    fits={(f['parameter'],f['lead_bucket']):f for f in p['fits']}
    withheld=collections.Counter(p['withheld'])
    vectors=[]
    for v in p['vectors']:
        key=(v['parameter'],v['lead_bucket']);r=rows.get((v['parameter'],v['valid_utc']));f=fits[key]
        if r is not None and issue-utc(f['latest_observed_utc'])<=timedelta(hours=48):
            vectors.append(make_vector(r,v['member_values'],f,rows.get(('precipitation',v['valid_utc']))))
        else:withheld[f"{v['parameter']}:{'elapsed_before_final_issue' if r is None else 'stale_at_final_issue'}"]+=1
    p['vectors']=vectors
    used={(v['parameter'],v['lead_bucket']) for v in vectors}
    p['fits']=[fits[k] for k in sorted(used)]
    p['withheld']=dict(withheld)


def validate(data):
    if 'uncertainty_portfolio' not in data:return  # pre-v1 archives remain valid
    p=data['uncertainty_portfolio'];init=utc(data['initialization_utc']);issue=utc(data['issued_at_utc'])
    if p.get('contract')!=CONTRACT or p.get('status')!=STATUS or p.get('fixed_evidence_sha256')!=EVIDENCE_SHA256:
        raise ValueError('invalid uncertainty portfolio integrity contract')
    fits={}
    for f in p['fits']:
        key=(f['parameter'],f['lead_bucket']);n=f['training_n'];unique=f['distinct_valid_times'];days=f['distinct_days']
        first,last,latest=map(utc,(f['first_valid_utc'],f['last_valid_utc'],f['latest_observed_utc']))
        if (key in fits or key[0] not in PARAMS or key[1] not in GROUPS or f['window_days']!=30
                or not 40<=unique<=n or not 15<=days<=31 or days>unique
                or not init-timedelta(days=30)<=first<=last<=latest<init or issue-latest>timedelta(hours=48)
                or set(f['levels'])!=set(LEVELS)):
            raise ValueError('invalid uncertainty fit support or chronology')
        prev=None
        for label in LEVELS:
            q=f['levels'][label];lo,hi,r=(q[k] for k in ('signed_lower','signed_upper','symmetric_radius'))
            if not all(numeric(x) for x in (lo,hi,r)) or lo>hi or r<0 or (prev and (lo>prev[0] or hi<prev[1] or r<prev[2])):
                raise ValueError('invalid uncertainty residual quantiles')
            prev=(lo,hi,r)
        fits[key]=f
    rows=raw_rows(data);seen=set();used=set()
    for v in p['vectors']:
        key=(v['parameter'],v['lead_bucket']);pair=(v['parameter'],v['valid_utc'])
        if (pair in seen or key not in fits or pair not in rows or not data['awos_freshness_gate_passed']
                or init<FIXED_CUTOFF or not set(CORE)<=set(data['source_models'])
                or v!=make_vector(rows[pair],v['member_values'],fits[key],rows.get(('precipitation',v['valid_utc'])))):
            raise ValueError('invalid uncertainty vector')
        seen.add(pair);used.add(key)
    if used!=set(fits):raise ValueError('unused uncertainty fit')


def interval_loss(y,b,level):
    lo,hi=b
    return lo<=y<=hi,hi-lo,hi-lo+2/(1-level)*(max(lo-y,0)+max(y-hi,0)),y<lo,y>hi


def weekly_delta_ci(cases,delta):
    """Paired week-block bootstrap, matching the predeclared replay design."""
    blocks=collections.defaultdict(list)
    for (t,*_),d in zip(cases,delta):blocks[t.date()-timedelta(days=t.weekday())].append(d)
    if len(blocks)<3:return None
    sums=np.array([sum(x) for _,x in sorted(blocks.items())]);ns=np.array([len(x) for _,x in sorted(blocks.items())])
    draw=np.random.default_rng(20261125).integers(0,len(ns),(2500,len(ns)))
    return np.quantile(sums[draw].sum(axis=1)/ns[draw].sum(axis=1),[.025,.975]).tolist()


def verify(forecasts,obs,now,obs_at):
    groups=collections.defaultdict(list);issued=collections.Counter();pending=collections.Counter()
    for data in forecasts:
        for v in data.get('uncertainty_portfolio',{}).get('vectors',[]):
            p=v['parameter'];t=utc(v['valid_utc']);issued[p]+=1
            y=obs_at(obs,t,p) if t<=now else None
            if y is None:pending[p]+=1;continue
            rain=obs_at(obs,t,'precipitation');regime='unknown' if rain is None else 'wet' if rain>=1 else 'dry'
            receipt=v['receipt_lead_hours']
            band=next(label for limit,label in ((12,'0-12h'),(24,'12-24h'),(48,'24-48h'),(72,'48-72h'),(96,'72-96h')) if receipt<=limit)
            for axis,bucket in (('all','all'),('initialization',v['lead_bucket']),('receipt',band)):
                for label in ('all',regime):groups[p,axis,bucket,label].append((t,y,v,regime))
    scores=[];support={}
    for (p,axis,bucket,regime),cases in sorted(groups.items()):
        for label,level in LEVELS.items():
            metrics={};losses={}
            for method in METHODS:
                results=[interval_loss(y,v['member_range'] if method=='member_range' else v['intervals'][label][method],level) for _,y,v,_ in cases]
                a=np.array(results,dtype=float)
                losses[method]=a[:,2]
                metrics[method]={'coverage':float(a[:,0].mean()),'mean_width':float(a[:,1].mean()),
                                 'interval_score':float(a[:,2].mean()),'below_n':int(a[:,3].sum()),'above_n':int(a[:,4].sum())}
            for method in ('rolling30_empirical','rolling30_signed'):
                delta=losses['fixed_empirical']-losses[method]
                metrics[method].update(score_reduction_vs_fixed=float(delta.mean()),ci95_vs_fixed=weekly_delta_ci(cases,delta))
            scores.append({'parameter':p,'lead_axis':axis,'lead_bucket':bucket,'observed_regime':regime,
                           'nominal_level':level,'n':len(cases),'distinct_valid_times':len({t for t,*_ in cases}),
                           'distinct_days':len({t.date() for t,*_ in cases}),'metrics':metrics})
    for p in PARAMS:
        cases=groups.get((p,'all','all','all'),[]);days=len({t.date() for t,*_ in cases});wet=len({t for t,_,_,r in cases if r=='wet'})
        support[p]={'issued_vectors':issued[p],'pending_or_unobserved_vectors':pending[p],
                    'verified_vectors':len(cases),'distinct_verified_days':days,'distinct_wet_valid_times':wet,
                    'review_minimum_sample_met':days>=30 and wet>=20}
    return {'contract':CONTRACT,'status':STATUS,'fixed_evidence_sha256':EVIDENCE_SHA256,
            'support':support,'scores':scores}
