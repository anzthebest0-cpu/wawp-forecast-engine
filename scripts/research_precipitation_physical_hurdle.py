"""Physical predictor QC/ablation and empirical hurdle distributions, shadow only."""
from __future__ import annotations
import argparse,hashlib,json,sqlite3
from contextlib import closing
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import expit,logit
from src.rainfall_shadow_replay import load_historical_rain_pairs,ACTIVE_MODELS
from src.rainfall_audit import DEFAULT_LOCATION
from scripts.research_precipitation_exploratory import common,blocks,climatology
from scripts.research_precipitation_predictor_ablation import full_awos,matrix,label,score,compare
from scripts.research_precipitation_adaptive import fit,predict,offset,supported

START=pd.Timestamp("2023-01-01");CUT=pd.Timestamp("2026-01-01");STOP=pd.Timestamp("2026-07-01")
FIELDS={"cape":(0,12000),"lifted_index":(-30,30),"temperature":(-20,60),"dewpoint":(-50,40),
        "humidity":(0,100),"pressure_msl":(850,1100),"wind_dir":(0,360),"wind_speed":(0,200)}
GROUPS={"instability_cape":["cape"],"instability_li":["lifted_index"],
        "moisture":["temperature","dewpoint","humidity"],"pressure":["pressure_msl"],"wind":["wind_dir","wind_speed"]}
ORIGINS=pd.date_range("2024-01-01","2026-06-01",freq="MS")

def load_physical(conn,pairs):
    cols=",".join(FIELDS)
    raw=pd.read_sql_query(f"SELECT id,{cols} FROM openmeteo_forecasts WHERE location=? AND run_init_utc='historical_forecast_api'",
        conn,params=(DEFAULT_LOCATION,))
    if raw.id.duplicated().any():raise ValueError("Duplicate source id")
    p=pairs[["id","model","valid_time_utc"]].merge(raw,on="id",how="left",validate="one_to_one")
    p=p.loc[(p.valid_time_utc>=START)&(p.valid_time_utc<STOP)].copy()
    inventory={}
    for k,(lo,hi) in FIELDS.items():
        v=pd.to_numeric(p[k],errors="coerce")
        bad=v.notna()&(~np.isfinite(v)|~v.between(lo,hi))
        p[k]=v.mask(bad)
        inventory[k]={"bad_range":int(bad.sum()),"missing":int(v.isna().sum()),"models":{}}
    # Exclude large thermodynamic inconsistency only from moisture candidates.
    inconsistent=p.dewpoint>p.temperature+0.5
    p.loc[inconsistent,["temperature","dewpoint","humidity"]]=np.nan
    for k in FIELDS:
        for m in ACTIVE_MODELS:
            s=p.loc[p.model==m];a=s.loc[s.valid_time_utc<CUT,k];b=s.loc[s.valid_time_utc>=CUT,k]
            inventory[k]["models"][m]={"dev_n":len(a),"dev_valid":int(a.notna().sum()),
              "test_n":len(b),"test_valid":int(b.notna().sum()),"dev_unique":int(a.nunique()),
              "dev_zero_fraction":float(a.eq(0).sum()/a.notna().sum()) if a.notna().any() else None}
    return p,{"field_qc":inventory,"dewpoint_above_temperature_plus_0_5":int(inconsistent.sum()),
      "screening_ranges":FIELDS,"unit_contract":"backfill maps Open-Meteo fields; wind requested in kn; defaults Celsius/hPa/%/J kg-1; old row metadata not independently verified"}

def physical_features(p,base_index,h,group,fields):
    # Choose fixed members by pre-2026 valid coverage only; all groups separate.
    dev=p.loc[p.valid_time_utc<CUT]
    selected=[]
    for m in ACTIVE_MODELS:
        d=dev.loc[dev.model==m,fields]
        if len(d)>100 and d.notna().all(axis=1).mean()>=.95 and all(d[k].nunique()>1 for k in fields):
            selected.append(m)
    if len(selected)<4:return None,selected
    d=p.loc[p.model.isin(selected),["valid_time_utc","model",*fields]].copy()
    d=d.dropna(subset=fields)
    if group=="moisture":
        d["dpd"]=(d.temperature-d.dewpoint).clip(lower=0); keys=["dpd","humidity"]
    elif group=="wind":
        rad=np.deg2rad(d.wind_dir)
        d["u"]=-d.wind_speed*np.sin(rad);d["v"]=-d.wind_speed*np.cos(rad)
        keys=["u","v"]
    elif group=="instability_cape":
        d["log_cape"]=np.log1p(d.cape);keys=["log_cape"]
    else:keys=fields
    x=d.groupby("valid_time_utc")[keys].mean()
    x=x.loc[d.groupby("valid_time_utc").model.nunique()==len(selected)].reindex(base_index)
    res=x.resample(f"{h}h",closed="right",label="right")
    return res.mean().where(res.count().eq(h)).dropna(),selected

def adaptive_predict(d,x,q,t,m):
    # Identical support and training cases for both nested arms.
    edge=t-pd.Timedelta(days=90);old=d.index<edge;recent=(d.index>=edge)&(d.index<t)
    model=fit(d.loc[old],q,x[old])
    if model is None:return None,False
    prob=predict(model,x[m])
    ok=supported(d.loc[recent],q)
    if ok:
        shift=offset(predict(model,x[recent]),label(d.loc[recent],q))
        prob=expit(logit(np.clip(prob,1e-6,1-1e-6))+shift)
    return prob,ok

def ablate(d,physical,q):
    x=matrix(d,q)[:,:2]
    xx=np.column_stack([x,physical.to_numpy()])
    rows=[]
    for t in ORIGINS:
        m=(d.index>=t)&(d.index<t+pd.offsets.MonthBegin(1))
        if not m.any():continue
        a,ok=adaptive_predict(d,x,q,t,m);b,ok2=adaptive_predict(d,xx,q,t,m)
        if a is None or b is None:continue
        if ok!=ok2:raise ValueError("Unequal fit support")
        rows.append(pd.DataFrame({"y":label(d.loc[m],q),"baseline":a,"physical":b,"offset_fit":ok},index=d.index[m]))
    if not rows:return {"status":"insufficient"}
    r=pd.concat(rows)
    def summary(z):
        if z.empty:return {"n":0}
        y=z.y.to_numpy();a=z.baseline.to_numpy();b=z.physical.to_numpy()
        return {"n":len(z),"wet":int(y.sum()),"offset_fit_fraction":float(z.offset_fit.mean()),
           "baseline":score(a,y),"physical":score(b,y),"paired":compare(b,a,y,z.index)}
    return {"status":"exploratory","development":summary(r.loc[r.index<CUT]),"reused_evaluation":summary(r.loc[r.index>=CUT])}

def crps_discrete(values,weights,y):
    # Exact E|X-y| - 1/2 E|X-X'|; no sampling or finite grid.
    order=np.argsort(values);v=np.asarray(values)[order];w=np.asarray(weights)[order]
    if not np.isclose(w.sum(),1) or (w<0).any():raise ValueError("Invalid probability")
    cw=np.cumsum(w)-w;cv=np.cumsum(v*w)-v*w
    return float(np.sum(w*abs(v-y))-np.sum(w*(v*cw-cv)))

def dist(p,wet,q):
    if len(wet)==0 or np.any(wet<q) or not 0<=p<=1:raise ValueError("Invalid hurdle")
    v,c=np.unique(wet,return_counts=True)
    return np.r_[0.,v],np.r_[1-p,p*c/c.sum()]

def dist_scores(v,w,y,qs):
    return [crps_discrete(v,w,y),float(np.dot(v,w)),*[float(w[v>=q].sum()) for q in qs]]

def hurdle(d,awos,h,q):
    # Censored amount target: values below q become zero. Exact threshold retained.
    x=matrix(d,q)[:,:2];raw=d[list(ACTIVE_MODELS)].to_numpy()
    actual=d.obs.to_numpy();qs=(q,5.,10.,20.)
    cl=blocks(awos,h);rows=[];meta=[]
    for t in ORIGINS:
        m=(d.index>=t)&(d.index<t+pd.offsets.MonthBegin(1))
        if not m.any():continue
        past=d.index<t;old=d.index<pd.Timestamp(f"{t.year}-01-01")
        base=fit(d.loc[old],q,x[old]);adapt,ok=adaptive_predict(d,x,q,t,m)
        if base is None or adapt is None:continue
        fixed=predict(base,x[m]);clp=climatology(cl.loc[cl.index<pd.Timestamp(f"{t.year}-01-01")],d.loc[m],q)
        wet=past&(actual>=q);pooled=actual[wet]
        if len(pooled)<30:continue
        split=float(np.median(x[wet,1]));low=actual[wet&(x[:,1]<=split)];high=actual[wet&(x[:,1]>split)]
        strat=len(low)>=30 and len(high)>=30
        for j,i in enumerate(np.flatnonzero(m)):
            y=float(actual[i] if actual[i]>=q else 0.)
            rv=np.where(raw[i]>=q,raw[i],0.)
            arms={"raw_ensemble":(rv,np.repeat(1/len(rv),len(rv))),
                  "climatology_hurdle":dist(float(clp[j]),pooled,q),
                  "fixed_hurdle":dist(float(fixed[j]),pooled,q),
                  "adaptive_hurdle":dist(float(adapt[j]),pooled,q),
                  "adaptive_stratified":dist(float(adapt[j]),low if strat and x[i,1]<=split else high if strat else pooled,q)}
            row={"actual":y,"offset_fit":ok,"stratified_fit":strat}
            for k,(v,w) in arms.items():
                s=dist_scores(v,w,y,qs)
                row[k+"_crps"]=s[0];row[k+"_mean"]=s[1]
                for j2,thr in enumerate(qs):row[k+"_p_"+str(thr)]=s[2+j2]
            rows.append(pd.DataFrame([row],index=[d.index[i]]))
        meta.append({"origin":str(t.date()),"wet_train":len(pooled),"low":len(low),"high":len(high),"stratified":strat})
    r=pd.concat(rows).sort_index()
    names=["raw_ensemble","climatology_hurdle","fixed_hurdle","adaptive_hurdle","adaptive_stratified"]
    def summary(s):
        y=s.actual.to_numpy()
        out={}
        # Reuse paired-score bootstrap on per-case CRPS by representing each
        # loss as squared sqrt(loss) against zero, with wet support handled separately.
        for k in names:
            a=s[k+"_crps"].to_numpy();v=s[k+"_mean"].to_numpy()
            out[k]={"CRPS":float(a.mean()),"mean_amount_bias":float((v-y).mean()),
                "mean_amount_MAE":float(abs(v-y).mean()),"thresholds":{str(thr):score(s[k+"_p_"+str(thr)].to_numpy(),(y>=thr).astype(int)) for thr in qs}}
        # Direct paired CRPS loss bootstrap (no event labels in the bootstrap).
        delta=s.adaptive_hurdle_crps-s.adaptive_stratified_crps
        day=(s.index+pd.Timedelta(hours=8)).normalize()
        b=((day-day.min()).days//14).to_numpy();ids=np.unique(b);ci=None
        if len(ids)>=8 and (y>=q).sum()>=20:
            sums=np.array([delta.to_numpy()[b==i].sum() for i in ids]);ns=np.array([(b==i).sum() for i in ids])
            rng=np.random.default_rng(20261214);j=rng.integers(0,len(ids),(5000,len(ids)))
            ci=np.quantile(sums[j].sum(axis=1)/ns[j].sum(axis=1),[.025,.975]).tolist()
        return {"n":len(s),"wet":int((y>=q).sum()),"observed_mean_censored":float(y.mean()),
            "offset_fit_fraction":float(s.offset_fit.mean()),"stratified_fit_fraction":float(s.stratified_fit.mean()),
            "scores":out,"stratified_vs_pooled_CRPS_gain":float(delta.mean()),"paired_14d_CI":ci}
    return {"development":summary(r.loc[r.index<CUT]),"reused_evaluation":summary(r.loc[r.index>=CUT]),
        "training_support":meta,"target":"censored amount: observation and raw forecast < occurrence threshold set to zero",
        "conditional_distribution":"empirical wet amounts, past-only pooled or split by median wet-training log mean forecast",
        "limitations":"No extrapolated tail, no gamma claim, no unconditional uncensored rainfall volume claim"}

def selftest():
    assert abs(crps_discrete(np.array([0.,2.]),np.array([.5,.5]),1.)-.5)<1e-12
    v,w=dist(.3,np.array([1.,2.,2.]),1.);assert np.isclose(w.sum(),1) and np.isclose(w[v>=1].sum(),.3)
    assert crps_discrete(np.array([2.]),np.array([1.]),1.)==1.
    print("PASS: discrete CRPS, hurdle normalization, threshold atom")

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--database",type=Path);ap.add_argument("--expected-sha256");ap.add_argument("--out",type=Path);a=ap.parse_args()
    if a.self_test:selftest();return
    if not a.database or not a.out or not a.expected_sha256:ap.error("verified snapshot required")
    if a.out.exists() or Path(str(a.database)+"-wal").exists():raise ValueError("Require closed source and new output")
    with a.database.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=a.expected_sha256:raise ValueError("Digest mismatch")
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Integrity failure")
        pairs,qc=load_historical_rain_pairs(conn);awos,aqc=full_awos(conn);p,inv=load_physical(conn,pairs)
    d=common(pairs);d=d.loc[(d.index>=START)&(d.index<STOP)]
    if (int((d.index<CUT).sum()),int((d.index>=CUT).sum()))!=(25660,4219):raise ValueError("Cohort mismatch")
    out={"scope":"research only, stitched history, reused evaluation, not issue-time verified","sha256":digest,"physical_qc":inv,"awos_qc":aqc,"pair_qc":qc,"physical":{},"hurdle":{}}
    for h,q in ((6,1.),(3,1.5)):
        b=blocks(d,h);key=f"{h}h_ge_{q}";out["physical"][key]={}
        for g,fields in GROUPS.items():
            f,m=physical_features(p,d.index,h,g,fields)
            r={"selected_models":m,"status":"insufficient_development_coverage"}
            if f is not None:
                idx=b.index.intersection(f.index);s=b.loc[idx]
                r.update(available_dev=int((idx<CUT).sum()),available_test=int((idx>=CUT).sum()),
                    parent_dev=int((b.index<CUT).sum()),parent_test=int((b.index>=CUT).sum()))
                if len(s)>100:r.update(ablate(s,f.loc[idx],q))
            out["physical"][key][g]=r
            print("Physical",key,g,json.dumps(r,allow_nan=False))
        # Primary hurdle only, to avoid multiplying exploratory comparisons.
        if h==6:
            r=hurdle(b,awos,h,q);out["hurdle"][key]=r
            print("Hurdle",key,json.dumps({k:v for k,v in r.items() if k!="training_support"},allow_nan=False))
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("QC summary",json.dumps({k:{"bad_range":v["bad_range"],"missing":v["missing"]} for k,v in inv["field_qc"].items()}))
    print("Physical and hurdle aggregate output complete")
if __name__=="__main__":main()
