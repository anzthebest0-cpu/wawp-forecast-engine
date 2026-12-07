"""Prospective, research-only WAWP forecasts from explicit provider cycles.

Never write the rolling database, official products or operational weights.
Candidate methods are predeclared; every scored prediction must have been
issued before its valid time, and every fitting outcome precedes model init.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import re
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from src.archive_single_runs import Pacer, fetch_one, inspect_response, verify_bundle
from src.model_registry import PREVIEW_MODEL_REGISTRY
from src import temperature_shadow, uncertainty_shadow, temperature_regime, cycle_shadow

UTC=timezone.utc
CORE=('CMA_GRAPES_GLOBAL','ECMWF_HRES','ECMWF_IFS_9KM','GFS_GLOBAL','ICON_SEAMLESS','METEOFRANCE_ARPEGE_WORLD','UKMO_GLOBAL_10KM')
IFS={'ECMWF_HRES','ECMWF_IFS_9KM'}
PARAMS={'temperature_2m':('°C',-10,55),'dew_point_2m':('°C',-30,45),'pressure_msl':('hPa',850,1100),'wind_speed_10m':('kn',0,150),'wind_direction_10m':('°',0,360),'precipitation':('mm',0,300)}
GROUPS={'12-24h':(12,18,24),'30-48h':(30,36,42,48),'54-72h':(54,60,66,72),'78-96h':(78,84,90,96)}
CONFIG={'temperature_2m':('quantile_map','GEM_GLOBAL'),'pressure_msl':('median_bias','JMA_GSM'),'dew_point_2m':('mae_weighted','JMA_GSM'),'wind_speed_10m':('mean_bias',None),'wind_direction_10m':('mae_weighted',None)}
DIURNAL_WINDOWS={'pressure_msl':dict(zip(GROUPS,(21,14,7,7))),'dew_point_2m':dict.fromkeys(GROUPS,14)}
WIND_HOURLY_GROUPS={'9-24h-hourly':tuple(range(9,25)),'25-48h-hourly':tuple(range(25,49)),'49-72h-hourly':tuple(range(49,73)),'73-96h-hourly':tuple(range(73,97))}
WIND_HOURLY_CANDIDATE='diurnal_bias_7_core_14d_hourly'
SPREAD='temperature_dewpoint_spread_2m'
SPREAD_CANDIDATE='diurnal_spread_7_core_14d_night_hourly'
WEST_SECTOR='west_sector_225_315_ge2kt'
WEST_CANDIDATES={'recent30_sector_frequency':'local_frequency','blend25_model75_recent30_sector':'vote_frequency_blend'}
SOURCE_CONTRACT='wawp-shadow-source-v1'
FORECAST_CONTRACT='wawp-prospective-shadow-v1'
INTEGRATED_CONTRACT='wawp-integrated-shadow-v1'
INTEGRATED_CORRECTED=('dew_point_2m','pressure_msl','wind_speed_10m')
INTEGRATED_FIELDS=tuple(PARAMS)
SOURCE_RETRY_DELAY_SECONDS=60
SOURCE_RETRY_MAX_MODELS=3


def digest(data):return hashlib.sha256(data).hexdigest()
def timestamp(t):return t.astimezone(UTC).isoformat()
def parse_time(s):
    t=datetime.fromisoformat(s)
    if t.tzinfo is None or t.utcoffset()!=timedelta(0):raise ValueError('explicit UTC required')
    return t.astimezone(UTC)


def choose_init(now):
    """Conservative eight-hour archive availability assumption, explicitly tested."""
    t=now.astimezone(UTC)-timedelta(hours=8)
    return t.replace(hour=(t.hour//12)*12,minute=0,second=0,microsecond=0)


def cycle_key(init):return init.strftime('%Y%m%d%HZ')


def scalar(v,var):
    lo,hi=(0,85) if var==SPREAD else (0,1) if var==WEST_SECTOR else PARAMS[var][1:]
    return float(v) if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and lo<=v<=hi else None


def _retryable_source_failure(info):
    """Only transient/availability failures; never retry bad identity or units."""
    status=info['status']
    if status=='transport_error':return True
    if status=='validation_rejected':return info.get('reason')=='insufficient primary data'
    if status!='provider_unavailable_or_rejected':return False
    reason=str(info.get('reason','')).lower()
    return info.get('http')==404 or (info.get('http') in (400,422) and any(
        phrase in reason for phrase in ('no data available','no data found','data is not available','run is not available','run not yet available')))


def capture_source(init,path,*,fetcher=fetch_one,wait=time.sleep):
    """One exact initialization, with one bounded recovery pass before freezing.

    Accepted bytes remain untouched. A provider rate limit stops all further
    requests; no substitution, relaxation, or retry of non-core members.
    """
    path=Path(path)
    if path.exists():raise FileExistsError(path)
    pacer=Pacer(1.5);records={};payloads={};first_failures={}
    def acquire(model):
        info,body=fetcher(model,init,pacer);info=dict(info)
        if info.get('model')!=model or parse_time(info['initialization_utc'])!=init:
            raise ValueError('source attempt identity mismatch')
        if (body is not None)!=(info['status']=='accepted'):
            raise ValueError('source attempt payload/status mismatch')
        if body is not None:
            if info.get('sha256')!=digest(body):raise ValueError('source checksum mismatch')
            info['member']=f'{model}.json';payloads[model]=body
        if info['status']=='rate_limited':pacer.stop.set()
        records[model]=info
        print(model,info['status'],flush=True)
    for model in PREVIEW_MODEL_REGISTRY:
        if pacer.stop.is_set():
            records[model]={'model':model,'initialization_utc':timestamp(init),'status':'not_attempted_rate_limit'}
        else:acquire(model)
    targets=[m for m in CORE if _retryable_source_failure(records[m])][:SOURCE_RETRY_MAX_MODELS]
    if targets and not pacer.stop.is_set():
        wait(SOURCE_RETRY_DELAY_SECONDS)
        for model in targets:
            if pacer.stop.is_set():break
            first_failures[model]=dict(records[model]);acquire(model)
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for model,body in payloads.items():z.writestr(records[model]['member'],body)
        data={'contract':SOURCE_CONTRACT,'initialization_utc':timestamp(init),'records':list(records.values()),
              'recovery':{'policy':'bounded-core-retry-v1','first_failures':list(first_failures.values())}}
        z.writestr('manifest.json',json.dumps(data,separators=(',',':')))
    return read_shadow_source(path)


def source_status(manifest):
    """Counts and model identities only; do not publish URLs or provider bodies."""
    finals={r['model']:r['status'] for r in manifest['records']}
    first={r['model']:r['status'] for r in manifest.get('recovery',{}).get('first_failures',[])}
    return {'core_accepted':sum(finals.get(m)=='accepted' for m in CORE),
            'core_expected':len(CORE),'missing_core':[m for m in CORE if finals.get(m)!='accepted'],
            'final_status_by_model':finals,'retried_models':list(first),
            'recovered_models':[m for m in first if finals.get(m)=='accepted']}


def read_shadow_source(path):
    with zipfile.ZipFile(path) as z:
        data=json.loads(z.read('manifest.json'));init=parse_time(data['initialization_utc']);rows=data['records']
        if data['contract']!=SOURCE_CONTRACT or len(rows)!=len(PREVIEW_MODEL_REGISTRY) or {x['model'] for x in rows}!=set(PREVIEW_MODEL_REGISTRY):raise ValueError('invalid source cohort')
        if 'recovery' in data:
            recovery=data['recovery'];attempts=recovery['first_failures'];models=[r['model'] for r in attempts]
            if (recovery['policy']!='bounded-core-retry-v1' or len(models)>SOURCE_RETRY_MAX_MODELS or len(models)!=len(set(models)) or
                any(m not in CORE for m in models) or any(parse_time(r['initialization_utc'])!=init or not _retryable_source_failure(r) for r in attempts)):
                raise ValueError('invalid source recovery evidence')
        result={};members={'manifest.json'}
        for r in rows:
            if parse_time(r['initialization_utc'])!=init:raise ValueError('source initialization mismatch')
            if r['status']!='accepted':continue
            member=r['member'];members.add(member);body=z.read(member)
            if digest(body)!=r['sha256'] or len(body)!=r['payload_bytes']:raise ValueError('source payload mismatch')
            detail=inspect_response(body,r['model'],init)
            if not all(r.get(k)==v for k,v in detail.items()):raise ValueError('source metadata mismatch')
            received=parse_time(r['retrieved_at_utc'])
            if received<init:raise ValueError('future initialization')
            result[(r['model'],init)]=(r['sha256'],json.loads(body),received)
        if set(z.namelist())!=members or len(z.namelist())!=len(members):raise ValueError('unexpected source members')
    return data,result


def load_training_archives(historical,shadow,init):
    """Bounded historical window. Duplicate records must match exact payload hashes."""
    start=init-timedelta(days=34);runs={};inventory={}
    def add(k,v):
        if not start<=k[1]<init:return
        if k in runs and runs[k][0]!=v[0]:raise ValueError(f'conflicting source payloads for {k}')
        runs[k]=v
    for f in sorted(Path(historical).glob('single-runs-*.zip')):
        m=verify_bundle(f);inventory[f.name]=digest(f.read_bytes())
        with zipfile.ZipFile(f) as z:
            for r in m['records']:
                if r['status']!='accepted':continue
                k=(r['model'],parse_time(r['initialization_utc']))
                add(k,(r['sha256'],json.loads(z.read(r['member'])),parse_time(r['retrieved_at_utc'])))
    for f in sorted(Path(shadow).glob('shadow-source-*.zip')):
        _,rows=read_shadow_source(f);inventory[f.name]=digest(f.read_bytes())
        for k,v in rows.items():add(k,v)
    return runs,inventory


def read_obs(folder):
    obs={};inventory={}
    for f in sorted(Path(folder).glob('000HLY.*.dat')):
        if not re.fullmatch(r'000HLY\.\d{6}\.dat',f.name):raise ValueError('unexpected hourly filename')
        raw=f.read_bytes();inventory[f.name]=digest(raw);lines=raw.decode('utf-8').splitlines()
        if not lines or 'WAWP' not in lines[0]:raise ValueError('not WAWP hourly data')
        for line in lines[4:]:
            a=line.split()
            if not a:continue
            if len(a)!=13 or a[0]!='000':raise ValueError('invalid hourly source row')
            t=datetime.strptime(a[1]+a[2],'%Y%m%d%H').replace(tzinfo=UTC)
            if t.strftime('%Y%m')!=f.name.split('.')[1] or t in obs:raise ValueError('duplicate or incorrect hourly period')
            def n(i,s=1):return None if '/' in a[i] else float(a[i])/s
            obs[t]=dict(zip(PARAMS,(n(5,10),n(6,10),n(4,10),n(9),n(8),n(12,10))))
    return obs,inventory


def west_sector(speed,direction):
    if speed is None:return None
    if speed<2:return 0.
    return float(225<=direction%360<=315) if direction is not None else None


def obs_at(obs,t,var):
    if var==WEST_SECTOR:
        return west_sector(obs_at(obs,t,'wind_speed_10m'),scalar(obs.get(t,{}).get('wind_direction_10m'),'wind_direction_10m'))
    if var==SPREAD:
        a=obs_at(obs,t,'temperature_2m');b=obs_at(obs,t,'dew_point_2m')
        return scalar(a-b,SPREAD) if a is not None and b is not None else None
    if var=='precipitation':
        values=[scalar(obs.get(t-timedelta(hours=i),{}).get(var),var) for i in range(6)]
        return None if None in values else sum(values)
    if var=='wind_direction_10m' and not (obs.get(t,{}).get('wind_speed_10m') or 0)>0:return None
    return scalar(obs.get(t,{}).get(var),var)


def forecast_at(runs,model,init,lead,var):
    if var==SPREAD:
        a=forecast_at(runs,model,init,lead,'temperature_2m');b=forecast_at(runs,model,init,lead,'dew_point_2m')
        return scalar(a-b,SPREAD) if a is not None and b is not None else None
    data=runs.get((model,init))
    if data is None:return None
    pay=data[1];a=pay['hourly'].get(var)
    if a is None or lead>=len(a) or pay['hourly_units'].get(var)!=PARAMS[var][0]:return None
    if var=='precipitation':
        values=[scalar(v,var) for v in a[lead-5:lead+1]]
        return None if len(values)!=6 or None in values else sum(values)
    if var=='wind_direction_10m':
        w=pay['hourly'].get('wind_speed_10m')
        if w is None or len(w)<=lead or not (w[lead] or 0)>0:return None
    return scalar(a[lead],var)


def family(members):
    w=np.array([.5 if m in IFS and IFS<=set(members) else 1. for m in members]);return w/w.sum()


def wrap(d):return (d+180)%360-180


def aggregate(x,w,circ=False):
    if not circ:return float(np.dot(x,w))
    z=np.exp(1j*np.deg2rad(x))@w
    return float(np.rad2deg(np.angle(z))%360) if abs(z)>1e-10 else None


def training_cases(runs,obs,members,var,group,init,days):
    lower=init-timedelta(days=days);rows=[]
    for r in sorted({t for _,t in runs if t.hour in (0,12) and t<init}):
        for lead in (GROUPS|WIND_HOURLY_GROUPS)[group]:
            t=r+timedelta(hours=lead)
            if not lower<=t<init:continue
            if var==SPREAD and (t.hour+8)%24 not in (*range(19,24),*range(0,8)):continue
            y=obs_at(obs,t,var);x=[forecast_at(runs,m,r,lead,var) for m in members]
            if y is not None and None not in x:rows.append((t,y,x))
    return rows


def eligible(rows,days):return len(rows)>=40 and len({r[0].date() for r in rows})>=math.ceil(.7*days)


def fit_predict(rows,x,members,var,method,valid=None):
    y=np.array([r[1] for r in rows]);X=np.array([r[2] for r in rows]);x=np.array(x);base=family(members);circ=var=='wind_direction_10m'
    err=wrap(X-y[:,None]) if circ else X-y[:,None]
    if method=='mae_weighted':
        w=base/np.maximum(np.mean(abs(err),axis=0),1e-6);w/=w.sum();return aggregate(x,.5*base+.5*w,circ)
    if method=='mean_bias':z=x-np.mean(err,axis=0)
    elif method=='median_bias':z=x-np.median(err,axis=0)
    elif method=='diurnal_bias':
        if valid is None or var not in {*DIURNAL_WINDOWS,'wind_speed_10m',SPREAD}:raise ValueError('diurnal target required')
        mean=err.mean(axis=0);local_hour=(valid.hour+8)%24
        sub=err[np.array([(r[0].hour+8)%24==local_hour for r in rows])]
        z=x-(.5*mean+.5*sub.mean(axis=0) if len(sub)>=12 else mean)
    elif method=='quantile_map':
        q=np.linspace(.05,.95,19);yp=np.quantile(y,q);z=[]
        for i in range(len(x)):
            xp=np.quantile(X[:,i],q);u,ix=np.unique(xp,return_index=True);z.append(x[i]+np.interp(x[i],u,(yp-xp)[ix]))
        z=np.array(z)
    else:raise ValueError('unknown candidate method')
    if var in ('wind_speed_10m',SPREAD):z=np.maximum(0,z)
    return aggregate(z,base)


def same_hour_persistence(obs,valid,init,var):
    t=valid-timedelta(hours=24)
    while t>init:t-=timedelta(hours=24)
    if init-t>timedelta(hours=48):return None
    v=obs_at(obs,t,var)
    return (float(v>=1) if var=='precipitation' else v) if v is not None else None


def build_forecast(init,issued,source,current,history,obs,obs_inventory,train_inventory):
    if issued<init or any(v[2]>issued for v in current.values()):raise ValueError('source not available at issuance')
    latest=max((t for t in obs if t<init),default=None);fresh=latest is not None and issued-latest<=timedelta(hours=48)
    fresh_by_var={var:any(t<init and issued-t<=timedelta(hours=48) and obs_at(obs,t,var) is not None for t in obs) for var in CONFIG}
    rows=[];withheld=collections.Counter();cache={}
    for group,leads in GROUPS.items():
        for lead in leads:
            valid=init+timedelta(hours=lead)
            if valid<=issued:continue
            for var in PARAMS:
                if var=='precipitation' and valid-timedelta(hours=6)<issued:continue
                core_values=[forecast_at(current,m,init,lead,var) for m in CORE]
                if None in core_values:withheld[f'{var}:core_missing']+=1;continue
                circ=var=='wind_direction_10m';rain=var=='precipitation';base=family(CORE)
                core_raw=aggregate(np.array(core_values)>=1,base) if rain else aggregate(core_values,base,circ)
                if core_raw is None:withheld[f'{var}:undefined_circular_mean']+=1;continue
                persist=same_hour_persistence(obs,valid,init,var)
                common={'parameter':var,'lead_bucket':group,'lead_hours':lead,'valid_utc':timestamp(valid),'receipt_lead_hours':(valid-issued).total_seconds()/3600,'raw_core':core_raw,'persistence':persist}
                # Baseline is always retained; each candidate has its own exact cohort baseline.
                rows.append({**common,'candidate':'raw_core','members':list(CORE),'method':'family_equal','window_days':None,'prediction':core_raw,'raw_same_cohort':core_raw,'training_n':0})
                if rain:continue # uncalibrated threshold exceedance only
                method,extra=CONFIG[var]
                variants=[CORE]
                if extra:variants.append(CORE+(extra,))
                for members in variants:
                    x=[forecast_at(current,m,init,lead,var) for m in members]
                    if None in x:withheld[f'{var}:{len(members)}_feed_missing']+=1;continue
                    raw=aggregate(x,family(members),circ)
                    if raw is None:continue
                    methods=[(method,days) for days in (14,30)]
                    if members==CORE and var in DIURNAL_WINDOWS:methods.append(('diurnal_bias',DIURNAL_WINDOWS[var][group]))
                    for method_name,days in methods:
                        k=(group,var,members,days)
                        if k not in cache:cache[k]=training_cases(history,obs,members,var,group,init,days) if fresh and fresh_by_var[var] else []
                        tr=cache[k]
                        if not eligible(tr,days):withheld[f'{var}:{len(members)}_{days}d_training_unavailable']+=1;continue
                        value=fit_predict(tr,x,members,var,method_name,valid)
                        if value is None or scalar(value,var) is None:withheld[f'{var}:invalid_candidate']+=1;continue
                        name=f'{method_name}_{len(members)}_{extra if len(members)>len(CORE) else "core"}_{days}d'
                        rows.append({**common,'candidate':name,'members':list(members),'method':method_name,'window_days':days,'prediction':value,'raw_same_cohort':raw,'training_n':len(tr),'training_days':len({a[0].date() for a in tr}),'training_last_valid_utc':timestamp(max(a[0] for a in tr))})
    # Independent hourly wind-speed cohort reproduces the expanded retrospective grid;
    # its immutable paired raw baseline is embedded on each candidate row.
    var='wind_speed_10m';days=14
    for group,leads in WIND_HOURLY_GROUPS.items():
        tr=training_cases(history,obs,CORE,var,group,init,days) if fresh and fresh_by_var[var] else []
        for lead in leads:
            valid=init+timedelta(hours=lead)
            if valid<=issued:continue
            x=[forecast_at(current,m,init,lead,var) for m in CORE]
            if None in x:withheld['wind_speed_10m:hourly_core_missing']+=1;continue
            if not eligible(tr,days):withheld['wind_speed_10m:hourly_14d_training_unavailable']+=1;continue
            raw=aggregate(x,family(CORE));value=fit_predict(tr,x,CORE,var,'diurnal_bias',valid)
            if scalar(value,var) is None:withheld['wind_speed_10m:hourly_invalid_candidate']+=1;continue
            rows.append({'parameter':var,'lead_bucket':group,'lead_hours':lead,'valid_utc':timestamp(valid),'receipt_lead_hours':(valid-issued).total_seconds()/3600,'raw_core':raw,'persistence':same_hour_persistence(obs,valid,init,var),'candidate':WIND_HOURLY_CANDIDATE,'members':list(CORE),'method':'diurnal_bias','window_days':days,'prediction':value,'raw_same_cohort':raw,'training_n':len(tr),'training_days':len({a[0].date() for a in tr}),'training_last_valid_utc':timestamp(max(a[0] for a in tr))})
    # Derived nighttime T-Td proxy, not a visibility/fog forecast.
    var=SPREAD;days=14;recent=any(t<init and issued-t<=timedelta(hours=48) and obs_at(obs,t,var) is not None for t in obs)
    for group,leads in WIND_HOURLY_GROUPS.items():
        tr=training_cases(history,obs,CORE,var,group,init,days) if fresh and recent else []
        for lead in leads:
            valid=init+timedelta(hours=lead)
            if valid<=issued or (valid.hour+8)%24 not in (*range(19,24),*range(0,8)):continue
            x=[forecast_at(current,m,init,lead,var) for m in CORE]
            if None in x:withheld['temperature_dewpoint_spread:core_missing']+=1;continue
            if not eligible(tr,days):withheld['temperature_dewpoint_spread:training_unavailable']+=1;continue
            raw=aggregate(x,family(CORE));value=fit_predict(tr,x,CORE,var,'diurnal_bias',valid)
            if scalar(value,var) is None:withheld['temperature_dewpoint_spread:invalid_candidate']+=1;continue
            rows.append({'parameter':var,'lead_bucket':group,'lead_hours':lead,'valid_utc':timestamp(valid),'receipt_lead_hours':(valid-issued).total_seconds()/3600,'raw_core':raw,'persistence':same_hour_persistence(obs,valid,init-timedelta(microseconds=1),var),'candidate':SPREAD_CANDIDATE,'members':list(CORE),'method':'diurnal_bias','window_days':days,'prediction':value,'raw_same_cohort':raw,'training_n':len(tr),'training_days':len({a[0].date() for a in tr}),'training_last_valid_utc':timestamp(max(a[0] for a in tr))})
    # Experimental west-sector event score, based on the explicit 25/75 replay.
    var=WEST_SECTOR;days=30;recent=any(t<init and issued-t<=timedelta(hours=48) and obs_at(obs,t,var) is not None for t in obs)
    climate={h:[(t,obs_at(obs,t,var)) for t in sorted(obs) if init-timedelta(days=days)<=t<init and (t.hour+8)%24==h and obs_at(obs,t,var) is not None] for h in range(24)} if fresh and recent else {}
    for group,leads in WIND_HOURLY_GROUPS.items():
        for lead in leads:
            valid=init+timedelta(hours=lead)
            if valid<=issued:continue
            states=[]
            for model in CORE:
                sp=forecast_at(current,model,init,lead,'wind_speed_10m');data=current.get((model,init));dr=None
                if data:
                    p=data[1];a=p['hourly'].get('wind_direction_10m')
                    if a and lead<len(a) and p['hourly_units'].get('wind_direction_10m')=='°':dr=scalar(a[lead],'wind_direction_10m')
                states.append(west_sector(sp,dr) if sp is not None and dr is not None else None)
            if None in states:withheld['west_sector:core_missing']+=1;continue
            raw=aggregate(states,family(CORE));tr=climate.get((valid.hour+8)%24,[])
            if len(tr)<15:withheld['west_sector:recent30_training_unavailable']+=1;continue
            freq=sum(v for _,v in tr)/len(tr)
            for name,method in WEST_CANDIDATES.items():
                value=freq if method=='local_frequency' else .25*raw+.75*freq
                rows.append({'parameter':var,'lead_bucket':group,'lead_hours':lead,'valid_utc':timestamp(valid),'receipt_lead_hours':(valid-issued).total_seconds()/3600,'raw_core':raw,'persistence':same_hour_persistence(obs,valid,init-timedelta(microseconds=1),var),'candidate':name,'members':list(CORE),'method':method,'window_days':days,'prediction':value,'raw_same_cohort':raw,'local_frequency':freq,'training_n':len(tr),'training_days':len({t.date() for t,_ in tr}),'training_last_valid_utc':timestamp(max(t for t,_ in tr))})
    report={'contract':FORECAST_CONTRACT,'status':'research_only_not_operational','initialization_utc':timestamp(init),'issued_at_utc':timestamp(issued),'source_sha256':source,'source_models':sorted(m for m,_ in current),'latest_training_observation_utc':timestamp(latest) if latest else None,'awos_freshness_gate_passed':fresh,'observation_sha256':obs_inventory,'training_archive_sha256':train_inventory,'rows':rows,'withheld':dict(withheld)}
    attach_integrated(report)
    report['temperature_portfolio']=temperature_shadow.build(report,current,init,issued,forecast_at,fresh and fresh_by_var['temperature_2m'])
    temperature_regime.attach(report)
    report['uncertainty_portfolio']=uncertainty_shadow.build(report,current,history,obs,init,issued,forecast_at,training_cases,obs_at)
    validate_forecast(report)
    return report


def integrated_vectors(rows):
    """Derive one immutable, coherent same-cycle vector from existing shadow rows.

    Missing fits are genuine raw fallbacks; missing raw fields withhold the
    vector. The rain guard uses only the contemporaneous raw model vote,
    never the verifying rainfall. No second model acquisition or fit.
    """
    by_key={(r['valid_utc'],r['parameter'],r['candidate']):r for r in rows}
    times=sorted({r['valid_utc'] for r in rows if r['parameter']=='precipitation' and r['candidate']=='raw_core'})
    vectors=[]
    for valid in times:
        baseline={p:by_key.get((valid,p,'raw_core')) for p in INTEGRATED_FIELDS}
        if any(r is None for r in baseline.values()):continue
        lead=baseline['precipitation']['lead_hours'];bucket=baseline['precipitation']['lead_bucket']
        raw={p:r['prediction'] for p,r in baseline.items()}
        if raw['dew_point_2m']>raw['temperature_2m']:continue
        source_candidates={
            'dew_point_2m':'diurnal_bias_7_core_14d',
            'pressure_msl':f'diurnal_bias_7_core_{DIURNAL_WINDOWS["pressure_msl"][bucket]}d',
            'wind_speed_10m':WIND_HOURLY_CANDIDATE,
        }
        corrected=dict(raw);fit={}
        for p,name in source_candidates.items():
            r=by_key.get((valid,p,name))
            if r is None:
                fit[p]={'active':False,'candidate':name,'reason':'fit_withheld_raw_fallback'}
                continue
            if r['raw_core']!=raw[p] and abs(r['raw_core']-raw[p])>1e-10:
                raise ValueError('integrated raw cohort mismatch')
            corrected[p]=r['prediction']
            fit[p]={'active':True,'candidate':name,'window_days':r['window_days'],
                    'training_n':r['training_n'],'training_days':r['training_days'],
                    'training_last_valid_utc':r['training_last_valid_utc']}
        capped=corrected['dew_point_2m']>raw['temperature_2m']
        corrected['dew_point_2m']=min(corrected['dew_point_2m'],raw['temperature_2m'])
        guard=raw['precipitation']>=.5
        guarded=dict(raw if guard else corrected)
        # West-sector is an optional paired diagnostic: the integrated policy
        # uses the short-lead blend only, otherwise retains its raw vote.
        sector=by_key.get((valid,WEST_SECTOR,'blend25_model75_recent30_sector'))
        diagnostic=None if sector is None else {
            'raw':sector['raw_core'],
            'candidate':sector['prediction'] if lead<=24 else sector['raw_core'],
            'recent_frequency':sector['local_frequency'],
        }
        vectors.append({'valid_utc':valid,'lead_hours':lead,'lead_bucket':bucket,
                        'receipt_lead_hours':baseline['precipitation']['receipt_lead_hours'],
                        'raw':raw,'corrected':corrected,'guarded':guarded,
                        'forecast_wet_guard':guard,'dewpoint_capped':capped,
                        'fits':fit,'west_sector':diagnostic})
    return vectors


def attach_integrated(data):
    """Call also after final issuance-time row filtering; never mutate old archives."""
    data['integrated']={'contract':INTEGRATED_CONTRACT,'status':'research_only_no_promotion',
                        'vectors':integrated_vectors(data['rows'])}


def validate_forecast(data):
    if data['contract']!=FORECAST_CONTRACT or data['status']!='research_only_not_operational':raise ValueError('non-shadow product')
    init=parse_time(data['initialization_utc']);issued=parse_time(data['issued_at_utc']);keys=set()
    if issued<init or not re.fullmatch(r'[0-9a-f]{64}',data['source_sha256']):raise ValueError('invalid issuance/source digest')
    if not set(data['source_models'])<=set(PREVIEW_MODEL_REGISTRY):raise ValueError('unknown source model')
    for r in data['rows']:
        t=parse_time(r['valid_utc']);key=(r['parameter'],r['candidate'],t)
        if key in keys or t<=issued or t!=init+timedelta(hours=r['lead_hours']):raise ValueError('invalid forecast temporal identity')
        keys.add(key)
        var=r['parameter'];members=tuple(r['members'])
        hourly=r['lead_bucket'] in WIND_HOURLY_GROUPS
        if var not in {*PARAMS,SPREAD,WEST_SECTOR} or r['lead_hours'] not in (GROUPS|WIND_HOURLY_GROUPS).get(r['lead_bucket'],()) or not set(members)<=set(data['source_models']):raise ValueError('invalid forecast parameter, lead or members')
        if hourly and (var,r['candidate']) not in (('wind_speed_10m',WIND_HOURLY_CANDIDATE),(SPREAD,SPREAD_CANDIDATE),*((WEST_SECTOR,name) for name in WEST_CANDIDATES)):raise ValueError('unexpected hourly research candidate')
        if not hourly and (r['candidate'] in (WIND_HOURLY_CANDIDATE,SPREAD_CANDIDATE,*WEST_CANDIDATES) or var in (SPREAD,WEST_SECTOR)):raise ValueError('hourly candidate outside hourly bucket')
        if var==SPREAD and ((t.hour+8)%24 not in (*range(19,24),*range(0,8)) or any(scalar(r[k],SPREAD) is None for k in ('raw_core','raw_same_cohort'))):raise ValueError('invalid nighttime spread row')
        if r['parameter']=='precipitation' and (r['candidate']!='raw_core' or t-timedelta(hours=6)<issued):raise ValueError('unsafe rain forecast')
        if not all(math.isfinite(r[k]) for k in ('prediction','raw_core','raw_same_cohort','receipt_lead_hours')):raise ValueError('invalid numeric forecast')
        if abs(r['receipt_lead_hours']-(t-issued).total_seconds()/3600)>1e-8:raise ValueError('actual receipt lead mismatch')
        if var==WEST_SECTOR:
            freq=r.get('local_frequency');method=WEST_CANDIDATES.get(r['candidate'])
            if not hourly or members!=CORE or method!=r['method'] or scalar(freq,var) is None or any(scalar(r[k],var) is None for k in ('prediction','raw_core','raw_same_cohort')) or r['raw_core']!=r['raw_same_cohort'] or r['window_days']!=30 or not 15<=r['training_n']<=30 or not 15<=r['training_days']<=30 or not data['awos_freshness_gate_passed']:raise ValueError('invalid west-sector research row')
            last=parse_time(r['training_last_valid_utc']);expected=freq if method=='local_frequency' else .25*r['raw_core']+.75*freq
            if not init-timedelta(days=30)<=last<init or last.hour!=t.hour or abs(r['prediction']-expected)>1e-10:raise ValueError('invalid west-sector formula or training time')
            continue
        if var=='precipitation':
            if any(not 0<=r[k]<=1 for k in ('prediction','raw_core','raw_same_cohort')):raise ValueError('invalid rain probability')
        elif scalar(r['prediction'],var) is None:raise ValueError('outside research validity range')
        if r['candidate']=='raw_core':
            if members!=CORE or r['method']!='family_equal' or r['window_days'] is not None or r['prediction']!=r['raw_core'] or r['prediction']!=r['raw_same_cohort']:raise ValueError('raw baseline inconsistent')
        else:
            method,extra=CONFIG.get(var,(None,None));days=r['window_days'];allowed=[CORE]+([CORE+(extra,)] if extra else [])
            original=members in allowed and r['method']==method and days in (14,30)
            diurnal=members==CORE and r['method']=='diurnal_bias' and var in DIURNAL_WINDOWS and days==DIURNAL_WINDOWS[var][r['lead_bucket']]
            wind_hourly=hourly and members==CORE and r['method']=='diurnal_bias' and days==14 and r['raw_core']==r['raw_same_cohort']
            if not ((not hourly and (original or diurnal)) or wind_hourly) or r['training_n']<40 or r['training_days']<math.ceil(.7*days) or not data['awos_freshness_gate_passed'] or parse_time(r['training_last_valid_utc'])>=init:raise ValueError('unqualified or future training data')
    # Older immutable forecasts legitimately predate the integrated policy.
    if 'integrated' in data:
        z=data['integrated']
        if z.get('contract')!=INTEGRATED_CONTRACT or z.get('status')!='research_only_no_promotion' or z.get('vectors')!=integrated_vectors(data['rows']):
            raise ValueError('invalid integrated vector derivation')
    temperature_shadow.validate(data)
    temperature_regime.validate(data)
    uncertainty_shadow.validate(data)
    cycle_shadow.validate(data)
    return data


MATCHING_REASONS = (
    'matched', 'future_valid', 'awaiting_awos', 'before_awos_archive',
    'missing_awos_hour', 'invalid_or_unavailable_observation', 'no_awos_archive',
)


def observation_window(obs, now):
    """Only elapsed hourly archive timestamps establish verification coverage."""
    elapsed = [t for t in obs if t <= now]
    return (min(elapsed), max(elapsed)) if elapsed else (None, None)


def match_reason(obs, now, bounds, valid, *, rain_window=False, usable=False):
    """Classify each forecast row once, without imputing or scoring missing data."""
    if valid > now:
        return 'future_valid'
    first, last = bounds
    if last is None:
        return 'no_awos_archive'
    if valid > last:
        return 'awaiting_awos'
    required = [valid - timedelta(hours=i) for i in range(6 if rain_window else 1)]
    if min(required) < first:
        return 'before_awos_archive'
    if any(t not in obs for t in required):
        return 'missing_awos_hour'
    return 'matched' if usable else 'invalid_or_unavailable_observation'


def matching_summary(counts):
    result = {reason: int(counts[reason]) for reason in MATCHING_REASONS}
    result['total'] = sum(result.values())
    result['elapsed'] = result['total'] - result['future_valid']
    return result


def verify_integrated(forecasts,obs,now):
    """Common complete-vector scoring, all three variants on identical labels."""
    groups=collections.defaultdict(list);pending=0;issued_vectors=0;active_vectors=0
    counts=collections.Counter();bounds=observation_window(obs,now)
    for f in forecasts:
        for v in f.get('integrated',{}).get('vectors',[]):
            issued_vectors+=1;t=parse_time(v['valid_utc'])
            actual={p:obs_at(obs,t,p) for p in INTEGRATED_FIELDS} if t<=now else {}
            usable=bool(actual) and None not in actual.values() and actual['dew_point_2m']<=actual['temperature_2m']
            reason=match_reason(obs,now,bounds,t,rain_window=True,usable=usable)
            counts[reason]+=1
            if reason!='matched':pending+=1;continue
            wet=actual['precipitation']>=1;actual['precipitation']=float(wet)
            active=all(x['active'] for x in v['fits'].values());active_vectors+=int(active)
            for bucket in ('all',v['lead_bucket']):
                for regime in ('all','wet' if wet else 'dry'):
                    groups[bucket,regime].append((t,v,actual,active,wet))
    scores=[];joint_scores=[]
    for (bucket,regime),cases in sorted(groups.items()):
        joint={'lead_bucket':bucket,'observed_regime':regime,'n':len(cases)}
        for name in ('corrected','guarded'):
            diffs=np.array([[abs(v['raw'][p]-y[p])-abs(v[name][p]-y[p]) for p in INTEGRATED_CORRECTED] for _,v,y,_,_ in cases])
            joint[name]={'all_three_improved':int(np.sum(np.all(diffs>1e-10,axis=1))),
                         'at_least_two_improved':int(np.sum(np.sum(diffs>1e-10,axis=1)>=2)),
                         'at_least_two_worsened':int(np.sum(np.sum(diffs<-1e-10,axis=1)>=2))}
        joint['guard_hits']=sum(v['forecast_wet_guard'] and w for _,v,_,_,w in cases)
        joint['guard_misses']=sum(not v['forecast_wet_guard'] and w for _,v,_,_,w in cases)
        joint['guard_false_alarms']=sum(v['forecast_wet_guard'] and not w for _,v,_,_,w in cases)
        joint_scores.append(joint)
        for p in INTEGRATED_FIELDS:
            def loss(x,y):
                if p=='precipitation':return (x-y)**2
                if p=='wind_direction_10m':return abs(wrap(x-y))
                return abs(x-y)
            losses={name:float(np.mean([loss(v[name][p],y[p]) for _,v,y,_,_ in cases])) for name in ('raw','corrected','guarded')}
            scores.append({'parameter':p,'lead_bucket':bucket,'observed_regime':regime,
                           'metric':'Brier' if p=='precipitation' else 'circular_MAE' if p=='wind_direction_10m' else 'MAE',
                           'n':len(cases),'distinct_valid_times':len({t for t,*_ in cases}),
                           'distinct_days':len({t.date() for t,*_ in cases}),
                           'all_three_fits_active_n':sum(a for _,_,_,a,_ in cases),
                           'field_fit_active_n':sum(v['fits'].get(p,{}).get('active',False) for _,v,_,_,_ in cases),
                           'guard_active_n':sum(v['forecast_wet_guard'] for _,v,_,_,_ in cases),
                           'wet_distinct_times':len({t for t,_,_,_,w in cases if w}),
                           'loss':losses})
    all_cases=groups.get(('all','all'),[])
    days=len({t.date() for t,*_ in all_cases});wet_times=len({t for t,_,_,_,w in all_cases if w})
    active_days=len({t.date() for t,_,_,a,_ in all_cases if a})
    active_wet=len({t for t,_,_,a,w in all_cases if a and w})
    return {'contract':INTEGRATED_CONTRACT,'status':'research_only_no_promotion',
            'issued_vectors':issued_vectors,'pending_or_unobserved_vectors':pending,
            'matching':matching_summary(counts),
            'verified_vectors':len(all_cases),'all_three_fits_active_vectors':active_vectors,
            'distinct_verified_days':days,'distinct_wet_valid_times':wet_times,
            'distinct_all_fits_active_days':active_days,'distinct_all_fits_active_wet_times':active_wet,
            'review_minimum_sample_met':active_days>=30 and active_wet>=20,
            'scores':scores,'joint_scores':joint_scores}


def verify_forecasts(forecasts,obs,now,obs_inventory):
    """Score immutable prior predictions, never today's reforecast of past hours."""
    forecasts=list(forecasts)
    groups=collections.defaultdict(list);seen=set();pending=0
    counts=collections.Counter();bounds=observation_window(obs,now)
    for f in forecasts:
        data=validate_forecast(f);init=parse_time(data['initialization_utc']);issued=parse_time(data['issued_at_utc'])
        if init in seen:raise ValueError('duplicate issued initialization')
        seen.add(init)
        for r in data['rows']:
            valid=parse_time(r['valid_utc']);var=r['parameter']
            actual=obs_at(obs,valid,var) if valid<=now else None
            reason=match_reason(obs,now,bounds,valid,rain_window=var=='precipitation',usable=actual is not None)
            counts[reason]+=1
            if reason!='matched':pending+=1;continue
            rain=var=='precipitation';binary=rain or var==WEST_SECTOR;circ=var=='wind_direction_10m';actual=float(actual>=1) if rain else actual
            def loss(x):return (x-actual)**2 if binary else abs(wrap(x-actual) if circ else x-actual)
            p=r.get('persistence');groups[(var,r['candidate'],r['lead_bucket'])].append((valid,loss(r['prediction']),loss(r['raw_same_cohort']),loss(r['raw_core']),loss(p) if p is not None else None,actual))
    scores=[]
    for (var,candidate,group),v in sorted(groups.items()):
        arr=np.array([a[1:4] for a in v]);pv=[a for a in v if a[4] is not None]
        scores.append({'parameter':var,'candidate':candidate,'lead_bucket':group,'metric':'Brier' if var in ('precipitation',WEST_SECTOR) else 'MAE','n':len(v),'distinct_valid_times':len({a[0] for a in v}),'distinct_days':len({a[0].date() for a in v}),'event_pairs':sum(a[5]>=1 for a in v) if var in ('precipitation',WEST_SECTOR) else None,'candidate_loss':float(arr[:,0].mean()),'paired_same_cohort_raw_loss':float(arr[:,1].mean()),'paired_core_raw_loss':float(arr[:,2].mean()),'persistence_n':len(pv),'paired_persistence_loss':float(np.mean([a[4] for a in pv])) if pv else None,'candidate_loss_on_persistence_pairs':float(np.mean([a[1] for a in pv])) if pv else None})
    return {'contract':'wawp-shadow-verification-v1','as_of_utc':timestamp(now),'initializations':len(seen),'pending_or_unobserved_rows':pending,'matching':matching_summary(counts),'observation_sha256':obs_inventory,'scores':scores,'integrated':verify_integrated(forecasts,obs,now),'temperature_portfolio':temperature_shadow.verify(forecasts,obs,now,obs_at),'temperature_regime_attribution':temperature_regime.verify(forecasts,obs,now,obs_at),'uncertainty_portfolio':uncertainty_shadow.verify(forecasts,obs,now,obs_at),'cycle_distribution':cycle_shadow.verify(forecasts,obs,now,obs_at),'status':'research_only_no_automatic_promotion'}

