"""Immutable exact-cycle distribution comparison, research only.

The latest and previous 12-hour core distributions are compared on the
same future targets. Residual distributions are fitted separately for each
center using matched historical pairs. No operational decision is changed.
"""
from __future__ import annotations

import collections
import math
import re
from datetime import timedelta

import numpy as np

from src.temperature_shadow import CORE, GROUPS, utc
from src.uncertainty_shadow import weekly_delta_ci

CONTRACT='wawp-cycle-distribution-shadow-v1'
STATUS='research_only_no_promotion'
CONT={'temperature_2m':(-10,55),'dew_point_2m':(-30,45),'pressure_msl':(850,1100),'wind_speed_10m':(0,150)}
RAIN='precipitation'
FIELDS=(*CONT,RAIN)
LEADS={k:tuple(h for h in v if h<=84) for k,v in GROUPS.items()}
PRIOR=np.array([.5 if m in ('ECMWF_HRES','ECMWF_IFS_9KM') else 1. for m in CORE])/6


def digest_ok(v):return isinstance(v,str) and re.fullmatch(r'[0-9a-f]{64}',v) is not None


def valid_value(v,p):
    lo,hi=CONT[p] if p in CONT else (0,1800)
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and lo<=v<=hi


def members(runs,init,lead,p,forecast_at):
    values=[forecast_at(runs,m,init,lead,p) for m in CORE]
    return values if all(valid_value(v,p) for v in values) else None


def mean(values):return float(np.dot(values,PRIOR))


def raw_rows(data):return {(r['parameter'],r['valid_utc']):r for r in data['rows'] if r['candidate']=='raw_core'}


def fit_pairs(history,obs,init,issued,p,group,forecast_at,obs_at):
    """Use both original model cycles; observations strictly precede target init."""
    records=[];lower=init-timedelta(days=30)
    for cycle in sorted({t for _,t in history if t.hour in (0,12) and t<init}):
        prev=cycle-timedelta(hours=12)
        if any((m,c) not in history or history[m,c][2]>issued for c in (cycle,prev) for m in CORE):continue
        for lead in LEADS[group]:
            valid=cycle+timedelta(hours=lead)
            if not lower<=valid<init:continue
            y=obs_at(obs,valid,p)
            if y is None:continue
            # Same complete forecast rain window cohort as the revision replay.
            if members(history,cycle,lead,RAIN,forecast_at) is None or members(history,prev,lead+12,RAIN,forecast_at) is None:continue
            a=members(history,cycle,lead,p,forecast_at);b=members(history,prev,lead+12,p,forecast_at)
            if a is None or b is None:continue
            latest=mean(a);mixed=(latest+mean(b))/2
            records.append({'valid_utc':valid.isoformat(),'training_init_utc':cycle.isoformat(),
                            'latest_residual':float(y-latest),'mixed_residual':float(y-mixed)})
    distinct={r['valid_utc'] for r in records};days={utc(v).date() for v in distinct}
    if len(distinct)<40 or len(days)<15:return None
    return {'parameter':p,'lead_bucket':group,'samples':records,'training_n':len(records),
            'distinct_valid_times':len(distinct),'distinct_days':len(days),'last_valid_utc':max(distinct)}


def build(data,current,previous,previous_digest,history,obs,forecast_at,obs_at):
    init=utc(data['initialization_utc']);issued=utc(data['issued_at_utc']);prev=init-timedelta(hours=12)
    p={'contract':CONTRACT,'status':STATUS,'previous_initialization_utc':prev.isoformat(),
       'previous_source_sha256':previous_digest,'previous_receipts':{},'vectors':[],'fits':[],'withheld':{}}
    if not digest_ok(previous_digest) or data['training_archive_sha256'].get('shadow-source-'+prev.strftime('%Y%m%d%HZ')+'.zip')!=previous_digest:
        p['previous_source_sha256']=None;p['withheld']={'previous_source_unavailable':1};return p
    if any((m,prev) not in previous for m in CORE):p['withheld']={'previous_core_missing':1};return p
    if any(not prev<=previous[m,prev][2]<=init for m in CORE):p['withheld']={'previous_receipt_not_before_current_init':1};return p
    p['previous_receipts']={m:{'sha256':previous[m,prev][0],'retrieved_utc':previous[m,prev][2].isoformat()} for m in CORE}
    rows=raw_rows(data);fits={};withheld=collections.Counter();latest_obs={k:max((v for v in obs if v<init and obs_at(obs,v,k) is not None),default=None) for k in CONT}
    for group,leads in LEADS.items():
        for lead in leads:
            valid=init+timedelta(hours=lead);stamp=valid.isoformat()
            if valid-timedelta(hours=6)<issued:continue
            ra=members(current,init,lead,RAIN,forecast_at);rb=members(previous,prev,lead+12,RAIN,forecast_at)
            if (RAIN,stamp) not in rows or ra is None or rb is None:withheld['rain_cohort_missing']+=1;continue
            for k in FIELDS:
                a=ra if k==RAIN else members(current,init,lead,k,forecast_at);b=rb if k==RAIN else members(previous,prev,lead+12,k,forecast_at)
                if (k,stamp) not in rows or a is None or b is None:withheld[k+':core_missing']+=1;continue
                active=False
                if k in CONT:
                    key=(k,group);fresh=latest_obs[k]
                    if key not in fits:
                        fits[key]=fit_pairs(history,obs,init,issued,k,group,forecast_at,obs_at) if data['awos_freshness_gate_passed'] and fresh is not None and issued-fresh<=timedelta(hours=48) else None
                        if fits[key] is not None:fits[key]['latest_observed_utc']=fresh.isoformat()
                    active=fits[key] is not None
                    if not active:withheld[k+':residual_fit_unavailable']+=1
                r=rows[k,stamp]
                p['vectors'].append({'parameter':k,'valid_utc':stamp,'lead_hours':lead,'lead_bucket':group,
                                     'receipt_lead_hours':r['receipt_lead_hours'],'latest_members':a,'previous_members':b,'calibration_active':active})
    p['fits']=[f for f in fits.values() if f is not None];p['withheld']=dict(withheld)
    return p


def retime(data):
    p=data.get('cycle_distribution');
    if p is None:return
    rows=raw_rows(data);issue=utc(data['issued_at_utc']);fits={(f['parameter'],f['lead_bucket']):f for f in p['fits']};out=[];used=set()
    for v in p['vectors']:
        k=v['parameter'];t=v['valid_utc'];key=(k,v['lead_bucket'])
        if (k,t) not in rows or (RAIN,t) not in rows or utc(t)-timedelta(hours=6)<issue:continue
        v['receipt_lead_hours']=rows[k,t]['receipt_lead_hours']
        if v['calibration_active'] and issue-utc(fits[key]['latest_observed_utc'])>timedelta(hours=48):v['calibration_active']=False
        if v['calibration_active']:used.add(key)
        out.append(v)
    p['vectors']=out;p['fits']=[f for key,f in fits.items() if key in used]


def validate(data):
    if 'cycle_distribution' not in data:return
    p=data['cycle_distribution'];init=utc(data['initialization_utc']);issue=utc(data['issued_at_utc']);prev=init-timedelta(hours=12)
    if p.get('contract')!=CONTRACT or p.get('status')!=STATUS or utc(p['previous_initialization_utc'])!=prev:raise ValueError('invalid cycle research contract')
    sha=p['previous_source_sha256'];receipts=p['previous_receipts']
    if sha is not None and (not digest_ok(sha) or data['training_archive_sha256'].get('shadow-source-'+prev.strftime('%Y%m%d%HZ')+'.zip')!=sha):raise ValueError('unverified previous source')
    if p['vectors'] and (sha is None or set(receipts)!=set(CORE) or not set(CORE)<=set(data['source_models'])):raise ValueError('missing cycle provenance')
    if receipts and (set(receipts)!=set(CORE) or sha is None or any(not digest_ok(r['sha256']) or not prev<=utc(r['retrieved_utc'])<=init for r in receipts.values())):raise ValueError('invalid previous receipts')
    fits={}
    for f in p['fits']:
        key=(f['parameter'],f['lead_bucket']);samples=f['samples'];times={utc(r['valid_utc']) for r in samples};days={t.date() for t in times};seen=set()
        if key in fits or key[0] not in CONT or key[1] not in LEADS or len(times)<40 or len(days)<15 or len(samples)>240 or len(samples)!=f['training_n'] or len(times)!=f['distinct_valid_times'] or len(days)!=f['distinct_days'] or not init-timedelta(days=30)<=min(times)<=max(times)==utc(f['last_valid_utc'])<=utc(f['latest_observed_utc'])<init or issue-utc(f['latest_observed_utc'])>timedelta(hours=48) or not data['awos_freshness_gate_passed']:raise ValueError('invalid cycle calibration fit')
        for r in samples:
            t=utc(r['valid_utc']);c=utc(r['training_init_utc']);lead=(t-c).total_seconds()/3600
            if (c,t) in seen or c.hour not in (0,12) or c.minute or c.second or c.microsecond or lead not in LEADS[key[1]] or any(not isinstance(r[k],(int,float)) or isinstance(r[k],bool) or not math.isfinite(r[k]) or abs(r[k])>CONT[key[0]][1]-CONT[key[0]][0] for k in ('latest_residual','mixed_residual')):raise ValueError('invalid cycle residual sample')
            seen.add((c,t))
        fits[key]=f
    rows=raw_rows(data);seen=set();used=set()
    for v in p['vectors']:
        k=v['parameter'];stamp=v['valid_utc'];t=utc(stamp);row=rows.get((k,stamp));key=(k,v['lead_bucket']);a=v['latest_members'];b=v['previous_members']
        if ((k,stamp) in seen or k not in FIELDS or row is None or (RAIN,stamp) not in rows or t-timedelta(hours=6)<issue or v['lead_hours'] not in LEADS.get(v['lead_bucket'],()) or t!=init+timedelta(hours=v['lead_hours']) or v['receipt_lead_hours']!=row['receipt_lead_hours'] or len(a)!=7 or len(b)!=7 or not all(valid_value(x,k) for x in a+b)):raise ValueError('invalid cycle vector')
        raw=mean([float(x>=1) for x in a]) if k==RAIN else mean(a)
        if not math.isclose(raw,row['raw_core'],abs_tol=1e-10,rel_tol=0) or type(v['calibration_active']) is not bool or v['calibration_active']!=(key in fits):raise ValueError('invalid cycle baseline or fit link')
        if v['calibration_active']:used.add(key)
        seen.add((k,stamp))
    if used!=set(fits):raise ValueError('unused cycle calibration fit')


def crps(x,w,y):
    """Exact weighted empirical CRPS in O(n log n), no independence assumption."""
    x=np.asarray(x,float);w=np.asarray(w,float);order=np.argsort(x);x=x[order];w=w[order]
    acc=np.cumsum(w)-w;moment=np.cumsum(w*x)-w*x
    return max(0.,float(np.dot(w,abs(x-y))-np.dot(w,x*acc-moment)))


def calibrated(f,center,method):
    s=f['samples'];counts=collections.Counter(r['valid_utc'] for r in s);w=np.array([1/counts[r['valid_utc']] for r in s]);w/=w.sum()
    x=np.array([center+r[method+'_residual'] for r in s]);lo,hi=CONT[f['parameter']]
    return np.clip(x,lo,hi),w


def interval(x,w,y,level):
    order=np.argsort(x);x=np.asarray(x)[order];cdf=np.cumsum(np.asarray(w)[order]);cdf[-1]=1.
    lo,hi=(float(x[min(len(x)-1,np.searchsorted(cdf,q))]) for q in ((1-level)/2,(1+level)/2))
    return float(lo<=y<=hi),hi-lo,hi-lo+2/(1-level)*(max(lo-y,0)+max(y-hi,0))


def verify(forecasts,obs,now,obs_at):
    groups=collections.defaultdict(list);support={k:collections.Counter(dict.fromkeys(('issued','pending','verified','calibrated_verified'),0)) for k in FIELDS}
    for data in forecasts:
        p=data.get('cycle_distribution',{});fits={(f['parameter'],f['lead_bucket']):f for f in p.get('fits',[])}
        for v in p.get('vectors',[]):
            k=v['parameter'];t=utc(v['valid_utc']);support[k]['issued']+=1;y=obs_at(obs,t,k) if t<=now else None
            if y is None:support[k]['pending']+=1;continue
            a=v['latest_members'];b=v['previous_members'];rain=obs_at(obs,t,RAIN);regime='unknown' if rain is None else 'wet' if rain>=1 else 'dry'
            bands=None;events=None
            if k==RAIN:
                losses={};events={}
                for threshold in (1,5):
                    aa=mean([float(x>=threshold) for x in a]);bb=mean([float(x>=threshold) for x in b]);actual=float(y>=threshold)
                    preds={'latest':aa,'previous':bb,'mixed':(aa+bb)/2}
                    losses[str(threshold)]={n:(x-actual)**2 for n,x in preds.items()};events[str(threshold)]=(actual,preds)
                point=None;cal=None
            else:
                mu=mean(a);old=mean(b);mixed=(mu+old)/2
                losses={'continuous':{'latest':crps(a,PRIOR,y),'previous':crps(b,PRIOR,y),'mixed':crps(a+b,np.r_[PRIOR,PRIOR]/2,y)}}
                point={'latest':abs(mu-y),'previous':abs(old-y),'mixed':abs(mixed-y)};cal=None
                if v['calibration_active']:
                    f=fits[k,v['lead_bucket']];xx,ww=calibrated(f,mu,'latest');zz,vv=calibrated(f,mixed,'mixed')
                    cal={**losses['continuous'],'latest_residual':crps(xx,ww,y),'mixed_residual':crps(zz,vv,y)}
                    distributions={'latest':(a,PRIOR),'mixed':(a+b,np.r_[PRIOR,PRIOR]/2),'latest_residual':(xx,ww),'mixed_residual':(zz,vv)}
                    bands={str(level):{n:interval(x,w,y,level) for n,(x,w) in distributions.items()} for level in (.8,.9)}
            support[k]['verified']+=1;support[k]['calibrated_verified']+=int(cal is not None)
            receipt=v['receipt_lead_hours'];rband=next(label for limit,label in ((12,'0-12h'),(24,'12-24h'),(48,'24-48h'),(72,'48-72h'),(96,'72-96h')) if receipt<=limit)
            for axis,band in (('all','all'),('initialization',v['lead_bucket']),('receipt',rband)):
                for label in ('all',regime):groups[k,axis,band,label].append((t,losses,point,cal,regime,bands,events))
    scores=[]
    for (k,axis,band,regime),cases in sorted(groups.items()):
        for target in cases[0][1]:
            methods=cases[0][1][target];loss={m:np.array([c[1][target][m] for c in cases]) for m in methods}
            row={'parameter':k,'lead_axis':axis,'lead_bucket':band,'observed_regime':regime,'target':target,'metric':'Brier' if k==RAIN else 'CRPS',
                 'n':len(cases),'distinct_valid_times':len({c[0] for c in cases}),'scores':{m:float(a.mean()) for m,a in loss.items()},
                 'paired_ci95_vs_latest':{m:weekly_delta_ci(cases,loss['latest']-a) for m,a in loss.items() if m!='latest'}}
            if k!=RAIN:row['point_MAE']={m:float(np.mean([c[2][m] for c in cases])) for m in methods}
            else:
                event=[c[6][target] for c in cases];row['distinct_event_times']=len({c[0] for c in cases if c[6][target][0]})
                row['contingency_at_0_5']={}
                for m in methods:
                    hits=sum(y==1 and x[m]>=.5 for y,x in event);miss=sum(y==1 and x[m]<.5 for y,x in event);fa=sum(y==0 and x[m]>=.5 for y,x in event)
                    row['contingency_at_0_5'][m]={'hits':hits,'misses':miss,'false_alarms':fa,'CSI':hits/(hits+miss+fa) if hits+miss+fa else None}
            active=[c for c in cases if c[3] is not None]
            if active:
                row['calibrated_paired_n']=len(active);row['calibrated_scores']={m:float(np.mean([c[3][m] for c in active])) for m in active[0][3]}
                row['calibrated_paired_ci95_vs_latest']={m:weekly_delta_ci(active,np.array([c[3]['latest']-c[3][m] for c in active])) for m in active[0][3] if m!='latest'}
                row['intervals']={level:{m:dict(zip(('coverage','width','interval_score'),np.mean([c[5][level][m] for c in active],axis=0).tolist())) for m in active[0][5][level]} for level in active[0][5]}
            scores.append(row)
    for k in FIELDS:
        c=groups.get((k,'all','all','all'),[]);support[k]['distinct_verified_days']=len({v[0].date() for v in c});support[k]['distinct_wet_times']=len({v[0] for v in c if v[4]=='wet'})
        active=[v for v in c if v[3] is not None];support[k]['calibrated_distinct_days']=len({v[0].date() for v in active});support[k]['calibrated_distinct_wet_times']=len({v[0] for v in active if v[4]=='wet'})
        support[k]['raw_review_minimum_met']=support[k]['distinct_verified_days']>=30 and support[k]['distinct_wet_times']>=20
        support[k]['calibrated_review_minimum_met']=k!=RAIN and support[k]['calibrated_distinct_days']>=30 and support[k]['calibrated_distinct_wet_times']>=20
    return {'contract':CONTRACT,'status':STATUS,'support':{k:dict(v) for k,v in support.items()},'scores':scores}
