"""Read-only exploratory adaptive rainfall MOS; no receipt/lead claim."""
from __future__ import annotations
import argparse, hashlib, json, sqlite3
from contextlib import closing
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.optimize import brentq
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from src.rainfall_shadow_replay import load_historical_rain_pairs, ACTIVE_MODELS
from scripts.research_precipitation_exploratory import common, blocks, climatology
from scripts.research_precipitation_predictor_ablation import full_awos, matrix, label, score, compare

START=pd.Timestamp("2023-01-01")
CUT=pd.Timestamp("2026-01-01")
STOP=pd.Timestamp("2026-07-01")
WINDOWS=(30,60,90,180)
ARMS=("fixed_annual","expanding_monthly","rolling_30","rolling_60","rolling_90","rolling_180",
      "climate_informed","intercept_base_90","intercept_adjusted_90")
def supported(f,q):
    y=label(f,q); wet=f.index[y==1]
    return len(f)>=100 and min(int(y.sum()),int((1-y).sum()))>=20 and len((wet+pd.Timedelta(hours=8)).normalize().unique())>=10

def fit(a,q,cols):
    if not supported(a,q):return None
    return make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,solver="lbfgs")).fit(cols,label(a,q))

def predict(model,x):
    return model.predict_proba(x)[:,1]

def offset(p,y):
    z=logit(np.clip(p,1e-6,1-1e-6))
    # Fixed weak shrinkage toward no intercept change. No class weighting.
    return float(brentq(lambda d:float((expit(z+d)-y).sum()+d),-20,20))

def feature_climate(f,awos,q):
    result=np.empty(len(f))
    # Each year uses only preceding years; no future labels in training predictors.
    for yr in sorted(set(f.index.year)):
        mask=f.index.year==yr
        prior=awos.loc[awos.index<pd.Timestamp(f"{yr}-01-01")]
        if prior.empty:raise ValueError("No prior climatology")
        result[mask]=climatology(prior,f.loc[mask],q)
    return result

def run_target(hourly,awos,h,q):
    d=blocks(hourly.loc[(hourly.index>=START)&(hourly.index<STOP)],h)
    aw=blocks(awos,h)
    # No cross-origin label leakage: an end exactly at an origin is evaluated
    # in the later partition, and is never a training label for that origin.
    x=matrix(d,q)[:,:2]; cl=feature_climate(d,aw,q)
    xc=np.column_stack([x,logit(np.clip(cl,1e-6,1-1e-6))])
    y=label(d,q)
    records=[]; monthly=[]
    for t in pd.date_range("2024-01-01","2026-06-01",freq="MS"):
        stop=t+pd.offsets.MonthBegin(1)
        m=(d.index>=t)&(d.index<stop)
        if not m.any():continue
        old=d.index<pd.Timestamp(f"{t.year}-01-01")
        past=d.index<t
        base=fit(d.loc[old],q,x[old])
        if base is None:raise ValueError("Annual baseline insufficient")
        ref=predict(base,x[m])
        ps={"fixed_annual":ref,"raw_vote":x[m,0],"full_awos_climatology":cl[m]}
        flags={"fixed_annual":True,"raw_vote":True,"full_awos_climatology":True}
        for w in (None,*WINDOWS):
            keep=past if w is None else past&(d.index>=t-pd.Timedelta(days=w))
            k="expanding_monthly" if w is None else f"rolling_{w}"
            model=fit(d.loc[keep],q,x[keep])
            ps[k]=predict(model,x[m]) if model is not None else ref
            flags[k]=model is not None
        cm=fit(d.loc[old],q,xc[old])
        ps["climate_informed"]=predict(cm,xc[m]) if cm is not None else ref
        flags["climate_informed"]=cm is not None
        # Hold slopes fixed from data before a disjoint 90d calibration window.
        # Compare the unadjusted and intercept-adjusted models on the same slots.
        edge=t-pd.Timedelta(days=90)
        earlier=d.index<edge; recent=(d.index>=edge)&past
        bm=fit(d.loc[earlier],q,x[earlier])
        ok=bm is not None and supported(d.loc[recent],q)
        plain=predict(bm,x[m]) if bm is not None else ref
        shift=offset(predict(bm,x[recent]),y[recent]) if ok else 0.
        ps["intercept_base_90"]=plain
        ps["intercept_adjusted_90"]=expit(logit(np.clip(plain,1e-6,1-1e-6))+shift)
        flags["intercept_base_90"]=bm is not None
        flags["intercept_adjusted_90"]=ok
        records.append(pd.DataFrame({"y":y[m],**ps,**{f"fit_{k}":v for k,v in flags.items()}},index=d.index[m]))
        monthly.append({"month":str(t.date()),"n":int(m.sum()),"wet":int(y[m].sum()),
            "recent_n":int(recent.sum()),"recent_wet":int(y[recent].sum()),"intercept_shift":shift,
            "fit":flags,"mean_probability":{k:float(v.mean()) for k,v in ps.items()}})
    out=pd.concat(records).sort_index()
    if out.index.has_duplicates:raise ValueError("Overlapping origins")
    dev=out.loc[out.index<CUT]; test=out.loc[out.index>=CUT]
    def summarize(a):
        y=a.y.to_numpy()
        keys=[k for k in a.columns if k!="y" and not k.startswith("fit_")]
        s={k:score(a[k].to_numpy(),y) for k in keys}
        coverage={k:float(a[f"fit_{k}"].mean()) for k in keys}
        comps={k:compare(a[k].to_numpy(),a.fixed_annual.to_numpy(),y,a.index) for k in keys if k!="fixed_annual"}
        clim={k:compare(a[k].to_numpy(),a.full_awos_climatology.to_numpy(),y,a.index) for k in keys if k!="full_awos_climatology"}
        intercept=compare(a.intercept_adjusted_90.to_numpy(),a.intercept_base_90.to_numpy(),y,a.index)
        return {"n":len(a),"wet":int(y.sum()),"scores":s,"fit_fraction":coverage,"vs_fixed":comps,
            "vs_climatology":clim,"intercept_matched_gain":intercept}
    ds=summarize(dev); ts=summarize(test)
    # Exclude reference-only arms. Select by development point score and coverage
    # alone; do not claim superiority or tune from the reused 2026 evaluation.
    candidates=[k for k in ARMS if k!="intercept_base_90" and ds["fit_fraction"][k]>=.8]
    selected=min(candidates,key=lambda k:ds["scores"][k]["BS"])
    return {"development":ds,"reused_evaluation":ts,"development_selected":selected,
        "selection_rule":"lowest development BS among predeclared arms with >=80% actual fits; not confirmatory",
        "monthly_aggregates":monthly,"limitations":["Stitched historical stream; no verified issue/receipt times",
            "Rolling fits may use already elapsed 2026 matched labels; not frozen six-month training",
            "Monthly origins, 20 wet/dry and 10 wet dates screening, not power assurance",
            "Prior-year climatology only; no within-year updating of its seasonal reference",
            "Reused evaluation; no operational promotion"]}

def physical_inventory(conn):
    # Inventory only, not a new model experiment: no row values exported.
    cols={r[1] for r in conn.execute("PRAGMA table_info(openmeteo_forecasts)")}
    wanted=[c for c in sorted(cols) if any(k in c.lower() for k in ("cape","cin","humidity","dew","wind","pressure","water","lifted","temperature"))]
    return {"candidate_columns":wanted,"status":"schema inventory only; coverage, semantics and receipt eligibility unverified"}

def selftest():
    p=np.array([.4]*100);y=np.array([1]*20+[0]*80)
    d=offset(p,y);assert d<0 and .2<expit(logit(.4)+d)<.4
    idx=pd.date_range("2024-01-01 06:00",periods=240,freq="6h")
    f=pd.DataFrame({"obs":np.tile([0.,2.],120)},index=idx)
    assert supported(f,1.) and not supported(f.iloc[:20],1.)
    assert (f.index[f.index<pd.Timestamp("2024-02-01")]<pd.Timestamp("2024-02-01")).all()
    print("PASS: offset direction, support floors, origin cutoff")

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
        pairs,qc=load_historical_rain_pairs(conn);awos,awqc=full_awos(conn);inventory=physical_inventory(conn)
    frame=common(pairs)
    if (len(frame.loc[(frame.index>=START)&(frame.index<CUT)]),len(frame.loc[(frame.index>=CUT)&(frame.index<STOP)]))!=(25660,4219):
        raise ValueError("Cohort mismatch")
    out={"scope":"exploratory adaptive rainfall calibration","sha256":digest,"awos_qc":awqc,"pair_qc":qc,
        "physical_inventory":inventory,"targets":{}}
    for h,q in ((6,1.),(3,1.5)):
        k=f"{h}h_ge_{q}";r=run_target(frame,awos,h,q);out["targets"][k]=r
        print("Adaptive",k,json.dumps({n:v for n,v in r.items() if n!="monthly_aggregates"},allow_nan=False))
    print("Physical inventory",json.dumps(inventory))
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("Adaptive aggregate output complete")
if __name__=="__main__":main()
