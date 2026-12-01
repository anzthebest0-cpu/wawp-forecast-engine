"""Offline exact-cycle revision and CRPS research on the pinned regime holdout.

Only aggregate results are emitted; no production forecast or archive writes.
The June fit is exploratory (not an untouched historical holdout).
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr

from src import temperature_shadow as t

SHA='42822992bddf8b34b5039f3050bbb4240032b5c4bc2822171e9cd0fdd07c4ef8'
CORE=list(t.CORE)
PRIOR=np.array([.5 if m in ('ECMWF_HRES','ECMWF_IFS_9KM') else 1. for m in CORE])/6
CONT=('temperature_2m','dew_point_2m','pressure_msl','wind_speed_10m')
EVENT=('rain_ge1','rain_ge5')
CUTOFF=pd.Timestamp('2026-07-01',tz='UTC')


def crps(x,y,w):
    x=np.asarray(x,float);y=np.asarray(y,float);w=np.asarray(w,float)
    if (x.ndim!=2 or y.shape!=(len(x),) or w.shape!=(x.shape[1],) or not np.isfinite(x).all()
            or not np.isfinite(y).all() or not np.isfinite(w).all() or (w<0).any() or not np.isclose(w.sum(),1)):
        raise ValueError('invalid empirical distribution or observation')
    return abs(x-y[:,None])@w-.5*np.einsum('nij,i,j->n',abs(x[:,:,None]-x[:,None,:]),w,w)


def fit_weights(x,y,valid):
    """Conservative predeclared 50% family shrinkage of a convex CRPS fit."""
    if len(set(valid))<40 or len({v.date() for v in valid})<15:return None
    counts=pd.Series(valid).value_counts();rw=np.array([1/counts[v] for v in valid]);rw/=rw.sum()
    a=rw@abs(x-y[:,None]);b=np.einsum('n,nij->ij',rw,abs(x[:,:,None]-x[:,None,:]))
    result=minimize(lambda w: a@w-.5*w@b@w,PRIOR,jac=lambda w:a-b@w,
                    bounds=[(0,1)]*len(PRIOR),constraints=[{'type':'eq','fun':lambda w:w.sum()-1,'jac':lambda w:np.ones(len(w))}],
                    method='SLSQP',options={'ftol':1e-12,'maxiter':300})
    if not result.success or not np.isfinite(result.x).all() or (result.x<-1e-8).any() or abs(result.x.sum()-1)>1e-8:
        raise ValueError('CRPS fit failed')
    w=np.maximum(result.x,0);w/=w.sum();return .5*PRIOR+.5*w


def week_ci(valid,delta):
    weeks=pd.Series(valid).dt.normalize()-pd.to_timedelta(pd.Series(valid).dt.weekday,unit='D')
    q=pd.DataFrame({'week':weeks.to_numpy(),'delta':delta}).groupby('week').delta.agg(['sum','size'])
    if len(q)<3:return None
    draw=np.random.default_rng(20261201).integers(0,len(q),(2500,len(q)))
    return np.quantile(q['sum'].to_numpy()[draw].sum(1)/q['size'].to_numpy()[draw].sum(1),[.025,.975]).tolist()


def summary(q,losses,ref):
    return {'n':len(q),'distinct_valid_times':int(q.valid.nunique()),'distinct_days':int(q.valid.dt.date.nunique()),
            'scores':{k:float(v.mean()) for k,v in losses.items()},
            'paired_reduction_ci95':{k:week_ci(q.valid.to_list(),losses[ref]-v) for k,v in losses.items() if k!=ref}}


def pairs(q):
    """Previous exact 12h initialization, same valid instant and parameter."""
    prev=q[['parameter','init','valid','split','actual',*CORE]].copy()
    prev['init']+=pd.Timedelta(hours=12)
    out=q.merge(prev,on=['parameter','init','valid','split'],suffixes=('','_prev'),validate='one_to_one')
    if not np.allclose(out.actual,out.actual_prev,rtol=0,atol=1e-10):raise ValueError('mismatched observation')
    return out


def analyze(d):
    if d.duplicated(['parameter','init','valid','split']).any():raise ValueError('duplicate cases')
    if not ((d.valid-d.init)==pd.to_timedelta(d.lead,unit='h')).all():raise ValueError('mismatched forecast identity')
    result={'distributions':[],'revisions':[],'fit_comparison':[],'member_revisions':[]}
    for (p,split),q in d[d.parameter.isin((*CONT,*EVENT))].groupby(['parameter','split']):
        for band,g in [('all',q),*q.groupby('group')]:
            x=g[CORE].to_numpy();y=g.actual.to_numpy();mu=x@PRIOR
            if not np.allclose(mu,g.raw,atol=1e-10,rtol=0):raise ValueError('raw family baseline mismatch')
            loss={'family_raw':crps(x,y,PRIOR),'point_mean':abs(mu-y)} if p in CONT else {'family_raw':(mu-y)**2}
            result['distributions'].append({'parameter':p,'split':split,'group':band,'metric':'CRPS' if p in CONT else 'Brier',**summary(g,loss,'family_raw')})
        j=pairs(q)
        for band,g in [('all',j),*j.groupby('group')]:
            if g.empty:continue
            x=g[CORE].to_numpy();old=g[[m+'_prev' for m in CORE]].to_numpy();y=g.actual.to_numpy();mu=x@PRIOR;prior=old@PRIOR
            delta=abs(mu-prior);err=abs(mu-y)
            rho=float(spearmanr(delta,err).statistic) if len(set(delta))>1 and len(set(err))>1 else None
            if p in CONT:
                loss={'latest':crps(x,y,PRIOR),'previous':crps(old,y,PRIOR),'cycle_mix':crps(np.c_[x,old],y,np.r_[PRIOR,PRIOR]/2)}
                point={'latest':float(err.mean()),'previous':float(abs(prior-y).mean()),'cycle_mean':float(abs((mu+prior)/2-y).mean())}
            else:
                loss={'latest':(mu-y)**2,'previous':(prior-y)**2,'cycle_mix':((mu+prior)/2-y)**2};point=None
            event_detail=None
            if p in EVENT:
                event_detail={}
                for name,pred in [('latest',mu),('previous',prior),('cycle_mix',(mu+prior)/2)]:
                    hit=int(((pred>=.5)&(y==1)).sum());miss=int(((pred<.5)&(y==1)).sum());fa=int(((pred>=.5)&(y==0)).sum())
                    event_detail[name]={'hits':hit,'misses':miss,'false_alarms':fa,'CSI':hit/(hit+miss+fa) if hit+miss+fa else None}
                event_detail['distinct_event_times']=int(g.loc[y==1,'valid'].nunique())
                event_detail['mean_observed_event_by_revision']={label:{'n':int(mask.sum()),'observed_rate':float(y[mask].mean()) if mask.any() else None} for label,mask in [('up',mu-prior>1e-10),('down',mu-prior<-1e-10),('unchanged',delta<=1e-10)]}
            result['revisions'].append({'parameter':p,'split':split,'group':band,'metric':'CRPS' if p in CONT else 'Brier',
                'mean_abs_revision':float(delta.mean()),'revision_error_spearman':rho,'point_MAE':point,**summary(g,loss,'latest')})
            result['revisions'][-1]['event_diagnostics']=event_detail
            if p in CONT:
                for k,m in enumerate(CORE):
                    change=abs(x[:,k]-old[:,k]);e=abs(x[:,k]-y)
                    result['member_revisions'].append({'parameter':p,'split':split,'group':band,'model':m,'n':len(g),
                        'mean_abs_revision':float(change.mean()),'MAE':float(e.mean()),
                        'revision_error_spearman':float(spearmanr(change,e).statistic) if len(set(change))>1 and len(set(e))>1 else None})
    # Frozen June CRPS weight fit; July–August and November later targets.
    # Do not use prior April–May coefficient results as a new data split claim.
    for (p,band),q in d[d.parameter.isin(CONT)].groupby(['parameter','group']):
        train=q[q.valid<CUTOFF];test=q[q.init>=CUTOFF];x=train[CORE].to_numpy();y=train.actual.to_numpy()
        w=fit_weights(x,y,train.valid.to_list())
        if w is None:continue
        for split,g in test.groupby('split'):
            x=g[CORE].to_numpy();y=g.actual.to_numpy();raw=x@PRIOR;weighted=x@w
            loss={'family_raw':crps(x,y,PRIOR),'crps_weighted':crps(x,y,w)}
            point={'family_raw':float(abs(raw-y).mean()),'crps_weighted':float(abs(weighted-y).mean())}
            if p=='temperature_2m':
                from src import temperature_regime as tr
                leadw=np.array([tr.FITS[band,'dual']['weights'][m] for m in CORE])
                loss['frozen_lead']=crps(x,y,leadw);point['frozen_lead']=float(abs(x@leadw-y).mean())
                daynight=np.array([[t.FITS[band,period,'dual']['weights'][m] for m in CORE] for period in g.local_period])
                loss['frozen_daynight']=np.array([crps(x[i:i+1],y[i:i+1],weights)[0] for i,weights in enumerate(daynight)])
                point['frozen_daynight']=float(abs((x*daynight).sum(axis=1)-y).mean())
            result['fit_comparison'].append({'parameter':p,'group':band,'split':split,'fit_n':len(train),'fit_last_valid':train.valid.max().isoformat(),
                'weights':dict(zip(CORE,map(float,w))),'point_MAE':point,
                **summary(g,loss,'family_raw')})
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);a=p.parse_args()
    if hashlib.sha256(a.archive.read_bytes()).hexdigest()!=SHA:raise ValueError('wrong research archive')
    with zipfile.ZipFile(a.archive) as z:d=pd.read_csv(z.open('holdout.csv.gz'),compression='gzip')
    d['init']=pd.to_datetime(d.init,utc=True);d['valid']=pd.to_datetime(d.valid,utc=True)
    print(json.dumps({'archive_sha256':SHA,'rows':len(d),'status':'exploratory_replay_not_operational',**analyze(d)},allow_nan=False))


if __name__=='__main__':main()
