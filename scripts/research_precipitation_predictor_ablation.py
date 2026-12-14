"""Bounded, exploratory precipitation predictor ablation on stitched history.
No issuance-time claim, no new data, no production writes. ML is development-gated.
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
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from lightgbm import LGBMClassifier
from src.rainfall_shadow_replay import load_historical_rain_pairs, ACTIVE_MODELS
from src.rainfall_audit import DEFAULT_LOCATION
from scripts.research_precipitation_exploratory import common, blocks, climatology, season_day

START=pd.Timestamp("2023-01-01")
CUT=pd.Timestamp("2026-01-01")
STOP=pd.Timestamp("2026-07-01")
FOLDS=[("2024-01-01","2024-07-01"),("2024-07-01","2025-01-01"),
       ("2025-01-01","2025-07-01"),("2025-07-01","2026-01-01")]
ARMS={"vote":[0],"vote_mean":[0,1],"spread":[0,1,2],"clock":[0,1,2,3,4],
      "clock_season":[0,1,2,3,4,5,6]}
FULL=ARMS["clock_season"]

def matrix(frame,q):
    a=frame[list(ACTIVE_MODELS)].to_numpy()
    local=frame.index+pd.Timedelta(hours=8)
    hour=2*np.pi*local.hour.to_numpy()/24
    season=2*np.pi*(season_day(local)-1)/365
    return np.column_stack([(a>=q).mean(axis=1),np.log1p(a.mean(axis=1)),
       np.log1p(a.std(axis=1)),np.sin(hour),np.cos(hour),np.sin(season),np.cos(season)])

def label(frame,q):
    return (frame.obs.to_numpy()>=q).astype(int)

def fit_predict(x,y,z,kind="ridge"):
    if min(int(y.sum()),int((1-y).sum()))<20:
        raise ValueError("Insufficient training classes")
    if kind=="ridge":
        m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,solver="lbfgs"))
    else:
        m=LGBMClassifier(objective="binary",n_estimators=20,max_depth=1,num_leaves=2,
            learning_rate=.05,min_child_samples=50,reg_lambda=1.,subsample=1.,
            colsample_bytree=1.,random_state=20261214,n_jobs=1,verbosity=-1,
            deterministic=True,force_col_wise=True)
    m.fit(x,y)
    return m.predict_proba(z)[:,1]

def score(p,y):
    return {"BS":float(np.mean((p-y)**2)),"AP":float(average_precision_score(y,p)) if y.sum() else None,
        "mean_probability":float(p.mean()),"prevalence":float(y.mean())}

def compare(p,ref,y,index):
    d=(ref-y)**2-(p-y)**2
    base=float(np.mean((ref-y)**2))
    result={"gain":float(d.mean()),"BSS":float(d.mean()/base) if base>0 else None,"intervals":{}}
    day=(index+pd.Timedelta(hours=8)).normalize()
    for width in (7,14,28):
        b=((day-day.min()).days//width).to_numpy()
        ids=np.unique(b)
        ci=None
        if len(ids)>=8 and y.sum()>=20:
            sums=np.array([d[b==i].sum() for i in ids])
            ns=np.array([(b==i).sum() for i in ids])
            rng=np.random.default_rng(20261214)
            j=rng.integers(0,len(ids),(5000,len(ids)))
            ci=np.quantile(sums[j].sum(axis=1)/ns[j].sum(axis=1),[.025,.975]).tolist()
        result["intervals"][str(width)]={"blocks":len(ids),"CI":ci}
    return result

def full_awos(conn):
    p=pd.read_sql_query("SELECT obs_time, rain_1h FROM awos_observations WHERE location=? AND obs_time>=? AND obs_time<? ORDER BY obs_time",
        conn,params=(DEFAULT_LOCATION,"2021-07-19 00:00:00","2026-01-01 00:00:00"))
    t=pd.to_datetime(p.obs_time,errors="coerce")
    y=pd.to_numeric(p.rain_1h,errors="coerce")
    bad=t.isna() | t.duplicated(keep=False) | (t.dt.minute!=0) | (t.dt.second!=0) | (t.dt.microsecond!=0) | ~np.isfinite(y) | (y<0)
    out=pd.DataFrame({"obs":y[~bad].to_numpy()},index=pd.DatetimeIndex(t[~bad])).sort_index()
    if out.empty: raise ValueError("No valid earlier AWOS")
    return out,{"input":len(p),"valid":len(out),"excluded":int(bad.sum()),
        "first_utc":str(out.index.min()),"last_utc":str(out.index.max())}

def lag_context(frame,h):
    # Previous complete block only; exact adjacency, never fill gaps.
    v=pd.Series(np.log1p(frame[list(ACTIVE_MODELS)].to_numpy().mean(axis=1)),index=frame.index)
    return v.reindex(frame.index-pd.Timedelta(hours=h)).to_numpy()

def ml_gate(train,q):
    """Exploratory development-only comparison, with no test-based selection."""
    pieces=[]; details=[]
    for lo,hi in FOLDS:
        a=train.loc[train.index<pd.Timestamp(lo)]
        b=train.loc[(train.index>=pd.Timestamp(lo))&(train.index<pd.Timestamp(hi))]
        y=label(a,q); o=label(b,q)
        support=len(o)>0 and min(int(o.sum()),int((1-o).sum()))>=20 and min(int(y.sum()),int((1-y).sum()))>=20
        row={"fold":lo,"train_n":len(y),"train_wet":int(y.sum()),"n":len(o),"wet":int(o.sum()),"supported":bool(support)}
        if support:
            x,z=matrix(a,q)[:,FULL],matrix(b,q)[:,FULL]
            r=fit_predict(x,y,z); p=fit_predict(x,y,z,"stump")
            row["ridge"]=score(r,o);row["stump"]=score(p,o)
            pieces.append((b.index,o,r,p))
        details.append(row)
    out={"folds":details,"supported_folds":len(pieces),"admitted":False,
         "scope":"stitched development only; not independent prospective ML admission"}
    if len(pieces)>=3:
        idx=pieces[0][0].append([p[0] for p in pieces[1:]])
        y,r,p=[np.concatenate([v[i] for v in pieces]) for i in (1,2,3)]
        c=compare(p,r,y,idx);ci=c["intervals"]["14"]["CI"]
        s,ref=score(p,y),score(r,y)
        out.update(paired=c,stump=s,ridge=ref)
        out["admitted"]=bool(c["BSS"] is not None and c["BSS"]>=.03 and ci and ci[0]>0
            and s["AP"]>ref["AP"] and any(d["supported"] and d["fold"][5:7]=="01" for d in details)
            and any(d["supported"] and d["fold"][5:7]=="07" for d in details))
    return out

def run_target(train,test,awos,h,q,enable_ml):
    a,b=blocks(train,h),blocks(test,h)
    # Split before accumulation: do not cross split boundaries.
    y,o=label(a,q),label(b,q)
    x,z=matrix(a,q),matrix(b,q)
    clim=blocks(awos,h)
    ps={"raw_vote":z[:,0],"matched_climatology":climatology(a,b,q),
        "full_awos_climatology":climatology(clim,b,q)}
    for name,cols in ARMS.items():ps[name]=fit_predict(x[:,cols],y,z[:,cols])
    out={"n":len(o),"wet":int(o.sum()),"train_n":len(y),"train_wet":int(y.sum()),
        "full_awos_climatology_train_n":len(clim),"full_awos_climatology_train_wet":int(label(clim,q).sum()),
        "scores":{k:score(p,o) for k,p in ps.items()},
        "vs_full_climatology":{k:compare(p,ps["full_awos_climatology"],o,b.index) for k,p in ps.items() if k!="full_awos_climatology"},
        "nested":{new:compare(ps[new],ps[old],o,b.index) for old,new in zip(ARMS,list(ARMS)[1:])}}
    # Separate paired subset for historical temporal context; no same-run proof.
    l1,l2=lag_context(a,h),lag_context(b,h)
    ma,mb=np.isfinite(l1),np.isfinite(l2)
    if min(int(y[ma].sum()),int((1-y[ma]).sum()))>=20 and mb.any():
        xx,zz=x[ma][:,FULL],z[mb][:,FULL]
        ref=fit_predict(xx,y[ma],zz)
        p=fit_predict(np.column_stack([xx,l1[ma]]),y[ma],np.column_stack([zz,l2[mb]]))
        out["stitched_previous_block"]={"n":int(mb.sum()),"wet":int(o[mb].sum()),"train_n":int(ma.sum()),
            "ridge":score(ref,o[mb]),"ridge_plus_previous":score(p,o[mb]),
            "paired":compare(p,ref,o[mb],b.index[mb]),"issue_time_eligible":False}
    if enable_ml:
        gate=ml_gate(a,q)
        out["ml_gate"]=gate
        if gate["admitted"]:
            p=fit_predict(x[:,FULL],y,z[:,FULL],"stump")
            out["ml_reused_test"]={"score":score(p,o),"vs_identical_ridge":compare(p,ps["clock_season"],o,b.index)}
    return out

def selftest():
    i=pd.date_range("2023-01-01 01:00",periods=480,freq="h")
    f=pd.DataFrame({m:np.tile([0.,0.,1.,0.,0.,0.,0.,0.,0.,0.,0.,0.],40) for m in ACTIVE_MODELS},index=i)
    f["obs"]=np.tile([0.,0.,2.,0.,0.,0.,0.,0.,0.,0.,0.,0.],40)
    b=blocks(f,6);assert len(b)==80 and len(blocks(f.drop(i[2]),6))==79
    assert np.isnan(lag_context(b,6)[0]) and np.isfinite(lag_context(b,6)[1])
    c=b.drop(b.index[1]);assert np.isnan(lag_context(c,6)[1])
    x=matrix(b,1.);y=label(b,1.);p=fit_predict(x,y,x);s=fit_predict(x,y,x,"stump")
    assert x.shape==(80,7) and np.isfinite(p).all() and np.isfinite(s).all()
    assert compare(p,p,y,b.index)["gain"]==0
    print("PASS: ablation feature shape, strict blocks, context gaps, ridge, LightGBM and paired-score invariants")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true")
    p.add_argument("--database",type=Path);p.add_argument("--expected-sha256");p.add_argument("--out",type=Path);a=p.parse_args()
    if a.self_test:selftest();return
    if not a.database or not a.expected_sha256 or not a.out:p.error("snapshot, digest and output required")
    if a.out.exists() or Path(str(a.database)+"-wal").exists():raise ValueError("Require closed source and new output")
    with a.database.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=a.expected_sha256:raise ValueError("Snapshot digest mismatch")
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Integrity failure")
        p,qc=load_historical_rain_pairs(conn);awos,awos_qc=full_awos(conn)
    d=common(p);train=d.loc[(d.index>=START)&(d.index<CUT)];test=d.loc[(d.index>=CUT)&(d.index<STOP)]
    if (len(train),len(test))!=(25660,4219):raise ValueError("Previous common cohort mismatch")
    out={"scope":"exploratory reused continuous history; not lead-aware or operational","sha256":digest,
        "awos_qc":awos_qc,"pair_qc":qc,"targets":{}}
    for h,q in ((6,1.),(3,1.5)):
        k=f"{h}h_ge_{q}";r=run_target(train,test,awos,h,q,h==6);out["targets"][k]=r
        print("Ablation",k,json.dumps(r,allow_nan=False))
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("AWOS climatology inventory",json.dumps(awos_qc))
    print("Ablation aggregate output complete")
if __name__=="__main__":main()
