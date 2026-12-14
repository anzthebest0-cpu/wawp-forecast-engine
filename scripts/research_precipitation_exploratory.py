"""Exploratory precipitation comparison on a single verified historical snapshot.
No writes to source, no operational activation, no lead or receipt-time claims.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from src.rainfall_shadow_replay import load_historical_rain_pairs, ACTIVE_MODELS
from src.quantile_mapper import (QuantileMapper, _fit_param, _score_before_after,
                                 _enabled_by_validation, apply_qm_value)
from src.event_window_verification import event_window_metrics_for_model
from scripts.research_precipitation_e1 import analyze, metrics

CUT=pd.Timestamp("2026-01-01")
STOP=pd.Timestamp("2026-07-01")
START=pd.Timestamp("2023-01-01")
QS=(.1,.5,1.,1.5,5.,10.,20.)

def common(p):
    if p.duplicated(["model","valid_time_utc"]).any():
        raise ValueError("Duplicate keys")
    if p.groupby("valid_time_utc").observed_rain.nunique(dropna=False).gt(1).any():
        raise ValueError("Inconsistent observations")
    x=p.pivot(index="valid_time_utc",columns="model",values="forecast_rain").reindex(columns=ACTIVE_MODELS)
    x["obs"]=p.groupby("valid_time_utc").observed_rain.first()
    return x.replace([np.inf,-np.inf],np.nan).dropna().loc[lambda d:(d>=0).all(axis=1)].sort_index()

def freq_fit(x,y,delta=.1):
    wet=np.sort(y[y>=delta])
    if len(wet)<20:
        return None
    pos=np.sort(x[x>0])
    if not len(pos):
        return None
    cutoff=pos[max(0,len(pos)-len(wet))]
    retained=pos[pos>=cutoff]
    knots,counts=np.unique(retained,return_counts=True)
    ranks=(np.cumsum(counts)-counts/2)/len(retained)
    targets=np.quantile(wet,ranks)
    return cutoff,knots,targets

def freq_apply(x,fit):
    if fit is None: return x.copy()
    cutoff,knots,targets=fit
    # Equal cutoff ties retained; dry forecasts never randomly wetted.
    return np.where(x>=cutoff,np.interp(x,knots,targets),0.)

def qm_arms(train,test):
    raw=test[list(ACTIVE_MODELS)].to_numpy()
    legacy=raw.copy(); prior=raw.copy(); improved=raw.copy()
    counts={}
    hist=pd.concat([train,test])
    for i,m in enumerate(ACTIVE_MODELS):
        fit=QuantileMapper(); fitted=0; fallback=0
        for day in test.index.normalize().unique():
            past=hist.loc[(hist.index>=day-pd.Timedelta(days=60)) & (hist.index<day)]
            fit=QuantileMapper()
            fit.fit_model(past,m,fc_col=m,obs_col="obs",log_fn=lambda *_:None)
            mask=test.index.normalize()==day
            # March 2026 seeds can contaminate reused Jan-Jun evaluation.
            # Main legacy control uses empirical fits only, identity otherwise.
            if fit.is_empirical(m):
                legacy[mask,i]=[fit.transform(float(v),m) for v in raw[mask,i]]
                fitted+=int(mask.sum())
            else:
                fallback+=int(mask.sum())
        x,y=train[m].to_numpy(),train.obs.to_numpy()
        q=_fit_param("rain",x,y)
        active=bool(q and q.get("n_events",0)>=50 and _enabled_by_validation("rain",_score_before_after("rain",x,y,q)))
        if active:
            prior[:,i]=[apply_qm_value(float(v),"rain",q) for v in raw[:,i]]
        f=freq_fit(x,y)
        improved[:,i]=freq_apply(raw[:,i],f)
        counts[m]={"legacy_empirical_hours":fitted,"legacy_identity_hours":fallback,
                   "database_prior_active":active,"frequency_map_fitted":f is not None,
                   "frequency_cutoff":float(f[0]) if f is not None else None}
    return {"raw":raw,"legacy_empirical":legacy,"db_historical_prior":prior,"frequency_qm":improved},counts

def dispersion(x):
    mean=x.mean(axis=1); sd=x.std(axis=1)
    r=np.divide(sd,mean,out=np.zeros_like(mean),where=mean>0)
    return mean*np.where((mean>=1)&(r>=2),np.minimum(1+.1*r,1.3),1)

def amount_results(arms,y):
    out={}
    for name,x in arms.items():
        for kind,v in (("median",np.median(x,axis=1)),("mean",x.mean(axis=1)),("enhanced_mean",dispersion(x))):
            out[name+"_"+kind]={str(q):metrics(v,y,q) for q in QS}
        # Preserve fixed raw member false-alarm subset, not post-map selection.
        if name!="raw":
            d={}
            for q in (1.,5.):
                mask=(arms["raw"]>=q)&(y[:,None]<q)
                a=float(arms["raw"][mask].sum())
                d[str(q)]={"raw_false_alarm_cells":int(mask.sum()),
                    "mapped_to_raw_volume":float(x[mask].sum()/a) if a else None}
            out[name+"_raw_false_alarm_volume"]=d
    return out

def blocks(frame,h):
    # Explicit nonoverlapping UTC interval ends; no missing hour is zero.
    if h==1: return frame.copy()
    r=frame.resample(f"{h}h",label="right",closed="right")
    return r.sum(min_count=h).where(r.count().eq(h)).dropna()

def season_day(index):
    # Map leap day to Feb 28 on a fixed 365-day calendar.
    return np.array([pd.Timestamp(2001,t.month,min(t.day,28) if t.month==2 else t.day).dayofyear for t in index])

def climatology(train,test,q):
    # Common-case 2023-25 AWOS only; not the final all-AWOS operational baseline.
    a,b=train.index+pd.Timedelta(hours=8),test.index+pd.Timedelta(hours=8)
    ad,bd=season_day(a),season_day(b)
    y=(train.obs.to_numpy()>=q)
    out=[]
    for day,hour in zip(bd,b.hour):
        dist=abs(ad-day); m=(np.minimum(dist,365-dist)<=30)&(a.hour==hour)
        if not m.any(): m=a.hour==hour
        if not m.any(): m=np.ones(len(a),bool)
        out.append((int(y[m].sum())+.5)/(int(m.sum())+1))
    return np.array(out)

def features(frame,q):
    a=frame[list(ACTIVE_MODELS)].to_numpy()
    return np.column_stack([(a>=q).mean(axis=1),np.log1p(a.mean(axis=1))])

def probability(train,test,q):
    x,z=features(train,q),features(test,q)
    y=(train.obs.to_numpy()>=q).astype(int)
    o=(test.obs.to_numpy()>=q).astype(int)
    if min(int(y.sum()),int((1-y).sum()))<20:
        return {"status":"training_support_insufficient","n":len(o),"wet":int(o.sum())}
    ps={"climatology_common_dev":climatology(train,test,q),"raw_vote":z[:,0]}
    for k,cols in (("vote_logistic",[0]),("ridge_vote_mean",[0,1])):
        model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,solver="lbfgs"))
        model.fit(x[:,cols],y)
        ps[k]=model.predict_proba(z[:,cols])[:,1]
    bs={k:float(np.mean((p-o)**2)) for k,p in ps.items()}
    # All cases scored, no tuning. Bootstrap paired loss by 14-day calendar blocks.
    days=(test.index+pd.Timedelta(hours=8)).normalize()
    block=((days-days.min()).days//14).to_numpy()
    ids=np.unique(block)
    comparisons={}
    for k in ("vote_logistic","ridge_vote_mean"):
        for ref in ("climatology_common_dev","raw_vote"):
            d=(ps[ref]-o)**2-(ps[k]-o)**2
            sums=np.array([d[block==i].sum() for i in ids])
            ns=np.array([(block==i).sum() for i in ids])
            ci=None
            if len(ids)>=8 and o.sum()>=20:
                rng=np.random.default_rng(20261214)
                idx=rng.integers(0,len(ids),(5000,len(ids)))
                vals=sums[idx].sum(axis=1)/ns[idx].sum(axis=1)
                ci=np.quantile(vals,[.025,.975]).tolist()
            comparisons[k+"_vs_"+ref]={"BSS":1-bs[k]/bs[ref] if bs[ref]>0 else None,
                "paired_BS_gain":float(d.mean()),"paired_14d_CI":ci}
    return {"status":"exploratory_reused_evaluation","n":len(o),"wet":int(o.sum()),
            "train_n":len(y),"train_wet":int(y.sum()),"calendar_blocks":len(ids),
            "BS":bs,"comparisons":comparisons}

def timing(test):
    x=test[list(ACTIVE_MODELS)].to_numpy(); result={}
    for name,v in (("median",np.median(x,axis=1)),("mean",x.mean(axis=1)),("any_member",x.max(axis=1))):
        f=pd.DataFrame({"Datetime":test.index,"forecast":v,"obs":test.obs.to_numpy()})
        m=event_window_metrics_for_model(f,threshold=1.,windows=(0,1,2),block_hours=3,block_threshold=1.,timestamp_label="interval_end")
        result[name]={key:{k:m[key].get(k) for k in ("sample_size","observed_events","forecast_events","hits","misses","false_alarms","POD","FAR","CSI","mean_abs_timing_error_h","mean_signed_timing_error_h")} for key in ("pm0h","pm1h","pm2h")}
    return result

def selftest():
    t=pd.date_range("2025-01-01 01:00",periods=240,freq="h")
    f=pd.DataFrame({m:np.tile([0.,.2,2.,0.],60) for m in ACTIVE_MODELS},index=t)
    f["obs"]=np.tile([0.,0.,4.,0.],60)
    assert len(blocks(f,6))==40 and len(blocks(f.drop(f.index[1]),6))==39
    fit=freq_fit(f[ACTIVE_MODELS[0]].to_numpy(),f.obs.to_numpy())
    assert fit is not None and freq_apply(np.array([0.]),fit)[0]==0.
    p=probability(f,f.copy(),.1)
    assert p["status"]=="exploratory_reused_evaluation" and p["wet"]==60
    a,c=qm_arms(f.iloc[:192],f.iloc[192:])
    assert all(v.shape==(48,8) for v in a.values())
    assert np.all(a["legacy_empirical"]>=0)
    assert timing(f)["median"]["pm0h"]["hits"]==60
    print("PASS: complete-block, missing-hour, dry tie, probability, QM and timing integration")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--database",type=Path);ap.add_argument("--expected-sha256");ap.add_argument("--out",type=Path)
    a=ap.parse_args()
    if a.self_test:selftest();return
    if not a.database or not a.out or not a.expected_sha256:ap.error("snapshot, digest and output required")
    if a.out.exists() or Path(str(a.database)+"-wal").exists():raise ValueError("Require closed snapshot and new output")
    with a.database.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=a.expected_sha256:raise ValueError("Digest mismatch")
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Integrity failure")
        p,qc=load_historical_rain_pairs(conn)
    e1=analyze(p,ACTIVE_MODELS)
    d=common(p);train=d.loc[(d.index>=START)&(d.index<CUT)];test=d.loc[(d.index>=CUT)&(d.index<STOP)]
    if len(test)!=4219 or len(train)<1000:raise ValueError("Cohort mismatch")
    arms,fit=qm_arms(train,test)
    probs={}
    for h,q in ((1,.5),(1,1.),(3,1.5),(6,1.)):
        probs[f"{h}h_ge_{q}"]=probability(blocks(train,h),blocks(test,h),q)
    out={"status":"exploratory_only","source_sha256":digest,"lead_aware":False,
         "train_complete_hours":len(train),"test_complete_hours":len(test),"qc":qc,
         "e1":e1,"qm_fit":fit,"amounts":amount_results(arms,test.obs.to_numpy()),
         "probabilities":probs,"timing":timing(test),
         "limitations":["Reused 2026 evaluation, not prospective validation",
           "Legacy empirical-only, excludes March 2026 seeds; rolling 60d refit",
           "Database historical prior algorithm replay, not actual runtime state",
           "Frequency map member-first with flat cap, no random dry wetting",
           "Probability fits frozen on 2023-25; common-case climatology, not full AWOS",
           "Eight stitched members, not seven-feed exact-cycle family cohort",
           "Native cadence and receipt chronology unresolved; timing diagnostic only"]}
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("E1 shared snapshot:",len(train),"development;",len(test),"evaluation")
    for k in ("raw_mean","legacy_empirical_mean","db_historical_prior_mean","frequency_qm_mean"):
        v=out["amounts"][k]["1.0"]
        print("QM",k,"MAE",round(v["MAE"],5),"bias",round(v["bias"],5),"CSI",v["CSI"],"FAR",v["FAR"])
    for k,v in probs.items():
        print("Occurrence",k,"n",v["n"],"wet",v["wet"],json.dumps(v.get("BS",{})),json.dumps(v.get("comparisons",{})))
    for k,v in out["timing"].items():
        print("Timing",k,json.dumps(v))
    print("Research aggregate output complete")

if __name__=="__main__":main()
