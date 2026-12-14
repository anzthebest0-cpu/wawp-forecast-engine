"""Bounded model-specific physics and adaptive wet-amount research, shadow only."""
from __future__ import annotations
import argparse,hashlib,json,sqlite3
from contextlib import closing
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import gamma
from scipy.special import expit,logit
from src.rainfall_shadow_replay import load_historical_rain_pairs,ACTIVE_MODELS
from scripts.research_precipitation_exploratory import common,blocks,climatology,season_day
from scripts.research_precipitation_predictor_ablation import full_awos,matrix,label,score,compare
from scripts.research_precipitation_adaptive import fit,predict,offset,supported
from scripts.research_precipitation_physical_hurdle import load_physical,physical_features,adaptive_predict,dist,dist_scores,crps_discrete,START,CUT,STOP,ORIGINS

CANDIDATES={"instability_cape":(["cape"],["ICON_SEAMLESS","UKMO_GLOBAL_10KM"]),
 "moisture":(["temperature","dewpoint","humidity"],["GFS_GLOBAL","UKMO_GLOBAL_10KM"]),
 "pressure":(["pressure_msl"],["ICON_SEAMLESS","UKMO_GLOBAL_10KM"]),
 "wind":(["wind_dir","wind_speed"],["ICON_SEAMLESS","UKMO_GLOBAL_10KM"])}
H=6;Q=1.;QS=(1.,5.,10.,20.)

def local_features(p,group,fields,model,hour_index):
    d=p.loc[p.model==model,["valid_time_utc",*fields]].dropna().set_index("valid_time_utc")
    if group=="moisture":
        d=pd.DataFrame({"dpd":(d.temperature-d.dewpoint).clip(lower=0),"rh":d.humidity})
    elif group=="wind":
        rad=np.deg2rad(d.wind_dir);d=pd.DataFrame({"u":-d.wind_speed*np.sin(rad),"v":-d.wind_speed*np.cos(rad)})
    elif group=="instability_cape":d=pd.DataFrame({"log_cape":np.log1p(d.cape)})
    d=d.reindex(hour_index)
    r=d.resample("6h",closed="right",label="right")
    return r.mean().where(r.count().eq(6)).dropna()

def model_physics(p,hourly):
    # On original eight-member rain common support, own-model rain baseline.
    b=blocks(hourly,H);out={}
    for g,(fields,models) in CANDIDATES.items():
        for m in models:
            name=m+"_"+g;f=local_features(p,g,fields,m,hourly.index)
            idx=b.index.intersection(f.index);d=b.loc[idx]
            r={"parent_dev":int((b.index<CUT).sum()),"parent_test":int((b.index>=CUT).sum()),
               "available_dev":int((idx<CUT).sum()),"available_test":int((idx>=CUT).sum())}
            v=d[m].to_numpy();x=np.column_stack([(v>=Q).astype(float),np.log1p(v)])
            z=np.column_stack([x,f.loc[idx].to_numpy()])
            rows=[]
            for t in ORIGINS:
                mask=(idx>=t)&(idx<t+pd.offsets.MonthBegin(1))
                if not mask.any():continue
                a,ok=adaptive_predict(d,x,Q,t,mask);c,ok2=adaptive_predict(d,z,Q,t,mask)
                if a is None or c is None:continue
                if ok!=ok2:raise ValueError("Unequal support")
                rows.append(pd.DataFrame({"y":label(d.loc[mask],Q),"base":a,"aug":c,"fit":ok},index=idx[mask]))
            if not rows:
                r["status"]="insufficient_support"
            else:
                s=pd.concat(rows)
                for split,data in (("development",s.loc[s.index<CUT]),("reused_evaluation",s.loc[s.index>=CUT])):
                    y=data.y.to_numpy()
                    if not len(y):r[split]={"n":0};continue
                    a,c=data.base.to_numpy(),data.aug.to_numpy()
                    r[split]={"n":len(data),"wet":int(y.sum()),"offset_fit_fraction":float(data.fit.mean()),
                       "baseline":score(a,y),"augmented":score(c,y),"paired":compare(c,a,y,data.index)}
                r["status"]="exploratory"
            out[name]=r
    return out

def loss_compare(loss,ref,index,wet):
    d=np.asarray(ref)-np.asarray(loss);mean=float(np.mean(ref))
    result={"gain":float(d.mean()),"skill":float(d.mean()/mean) if mean>0 else None,"intervals":{}}
    day=(index+pd.Timedelta(hours=8)).normalize()
    for width in (7,14,28):
        b=((day-day.min()).days//width).to_numpy();ids=np.unique(b);ci=None
        if len(ids)>=8 and wet>=20:
            sums=np.array([d[b==i].sum() for i in ids]);ns=np.array([(b==i).sum() for i in ids])
            rng=np.random.default_rng(20261214);j=rng.integers(0,len(ids),(5000,len(ids)))
            ci=np.quantile(sums[j].sum(axis=1)/ns[j].sum(axis=1),[.025,.975]).tolist()
        result["intervals"][str(width)]={"blocks":len(ids),"CI":ci}
    return result

def wet_support(values,index):
    return len(values)>=30 and len((index+pd.Timedelta(hours=8)).normalize().unique())>=10

def gamma_fit(wet):
    # Point mass at q and Gamma for positive excess; fixed support, no data shift.
    excess=wet[wet>Q]-Q
    if len(excess)<30 or len(np.unique(excess))<5:return None
    try:
        shape,_,scale=gamma.fit(excess,floc=0)
    except (ValueError,RuntimeError,FloatingPointError):return None
    if not np.isfinite([shape,scale]).all() or min(shape,scale)<=0:return None
    v=Q+gamma.ppf((np.arange(512)+.5)/512,shape,scale=scale)
    if not np.isfinite(v).all():return None
    atom=float(np.mean(wet==Q))
    return np.r_[Q,v],np.r_[atom,np.repeat((1-atom)/512,512)]

def distributions(d,awos):
    a=blocks(awos,H);x=matrix(d,Q)[:,:2];raw=d[list(ACTIVE_MODELS)].to_numpy();obs=d.obs.to_numpy()
    days=season_day(d.index+pd.Timedelta(hours=8));rows=[];meta=[]
    for t in ORIGINS:
        mask=(d.index>=t)&(d.index<t+pd.offsets.MonthBegin(1))
        if not mask.any():continue
        past=d.index<t;wet=past&(obs>=Q);pool=obs[wet]
        if not wet_support(pool,d.index[wet]):continue
        adapt,ok=adaptive_predict(d,x,Q,t,mask)
        if adapt is None:continue
        ap=a.loc[a.index<pd.Timestamp(f"{t.year}-01-01")]
        cl=climatology(ap,d.loc[mask],Q);awet=ap.obs.to_numpy();awet=awet[awet>=Q]
        if len(awet)<30:continue
        recent={}
        for w in (90,180):
            k=wet&(d.index>=t-pd.Timedelta(days=w));v=obs[k]
            recent[w]=(v if wet_support(v,d.index[k]) else pool,wet_support(v,d.index[k]))
        gf=gamma_fit(pool)
        meta.append({"origin":str(t.date()),"pooled_wet":len(pool),"recent_90_wet":int((wet&(d.index>=t-pd.Timedelta(days=90))).sum()),"recent_180_wet":int((wet&(d.index>=t-pd.Timedelta(days=180))).sum()),"gamma_fitted":gf is not None})
        for j,i in enumerate(np.flatnonzero(mask)):
            p=float(adapt[j]);y=float(obs[i] if obs[i]>=Q else 0.)
            rv=np.where(raw[i]>=Q,raw[i],0.)
            ds=abs(days-days[i]);season=wet&(np.minimum(ds,365-ds)<=30)
            v=obs[season];season_ok=wet_support(v,d.index[season])
            arms={"raw":(rv,np.repeat(1/len(rv),len(rv))),"awos_climatology":dist(float(cl[j]),awet,Q),
              "previous_climatology":dist(float(cl[j]),pool,Q),"pooled":dist(p,pool,Q),
              "rolling90":dist(p,recent[90][0],Q),"rolling180":dist(p,recent[180][0],Q),
              "seasonal":dist(p,v if season_ok else pool,Q),
              "gamma_atom":(np.r_[0.,gf[0]],np.r_[1-p,p*gf[1]]) if gf is not None else dist(p,pool,Q)}
            row={"y":y,"offset_fit":ok,"fit_rolling90":recent[90][1],"fit_rolling180":recent[180][1],"fit_seasonal":season_ok,"fit_gamma_atom":gf is not None}
            for k,(v,w) in arms.items():
                s=dist_scores(v,w,y,QS);row[k+"_loss"]=s[0];row[k+"_amount"]=s[1]
                for l,q in enumerate(QS):row[k+"_p_"+str(q)]=s[l+2]
            rows.append(pd.DataFrame([row],index=[d.index[i]]))
    r=pd.concat(rows).sort_index()
    def summary(s):
        y=s.y.to_numpy();wet=int((y>=Q).sum())
        keys=[k[:-5] for k in s.columns if k.endswith("_loss")]
        out={}
        for k in keys:
            loss=s[k+"_loss"].to_numpy();v=s[k+"_amount"].to_numpy()
            out[k]={"CRPS":float(loss.mean()),"bias":float((v-y).mean()),"MAE":float(abs(v-y).mean()),
                "threshold_scores":{str(q):score(s[k+"_p_"+str(q)].to_numpy(),(y>=q).astype(int)) for q in QS},
                "vs_pooled":loss_compare(loss,s.pooled_loss,s.index,wet),
                "vs_raw":loss_compare(loss,s.raw_loss,s.index,wet),
                "vs_awos_climatology":loss_compare(loss,s.awos_climatology_loss,s.index,wet)}
        return {"n":len(s),"wet":wet,"observed_mean":float(y.mean()),"scores":out,
            "fit_fraction":{k[4:]:float(s[k].mean()) for k in s if k.startswith("fit_")}}
    dev=summary(r.loc[r.index<CUT]);test=summary(r.loc[r.index>=CUT])
    candidates=["pooled"]+[k for k,v in dev["fit_fraction"].items() if v>=.8]
    chosen=min(candidates,key=lambda k:dev["scores"][k]["CRPS"])
    return {"development":dev,"reused_evaluation":test,"development_selected":chosen,"support":meta,
      "target":"amounts below 1 mm/6h set to zero","gamma":"point mass at threshold plus Gamma positive excess; 512 midpoint quantile approximation, including exceedances; no uncensored volume claim",
      "limitations":"Empirical conditional tail bounded by past samples; no independent verification; no censored shifted Gamma candidate without separately defined trace likelihood"}

def selftest():
    v=np.r_[np.ones(10),np.linspace(1.1,20,90)];g=gamma_fit(v)
    assert g is not None and np.isclose(g[1].sum(),1) and abs(g[1][0]-.1)<1e-12
    idx=pd.date_range("2025-01-01",periods=100,freq="6h")
    assert wet_support(v,idx)
    assert loss_compare(np.ones(100),np.ones(100),idx,100)["gain"]==0.
    assert crps_discrete(np.array([0.,2.]),np.array([.5,.5]),1.)==.5
    print("PASS: threshold atom, Gamma quadrature, wet support and paired CRPS")

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--self-test",action="store_true");ap.add_argument("--database",type=Path);ap.add_argument("--expected-sha256");ap.add_argument("--out",type=Path);a=ap.parse_args()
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
    out={"scope":"exploratory stitched history; no receipt or lead claims","sha256":digest,"pair_qc":qc,"awos_qc":aqc,"physical_qc":inv}
    out["physics"]=model_physics(p,d)
    for k,v in out["physics"].items():print("Model physics",k,json.dumps(v,allow_nan=False))
    r=distributions(blocks(d,H),awos);out["distributions"]=r
    for split in ("development","reused_evaluation"):
        s=r[split];print("Distribution",split,json.dumps({"n":s["n"],"wet":s["wet"],"fit_fraction":s["fit_fraction"],"scores":{k:{j:v[j] for j in ("CRPS","bias","MAE","vs_pooled","vs_raw","vs_awos_climatology")} for k,v in s["scores"].items()}},allow_nan=False))
    print("Development selected",r["development_selected"])
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("Model physics and adaptive distributions complete")
if __name__=="__main__":main()
