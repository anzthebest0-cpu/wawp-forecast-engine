"""Phase 8: group refit ablations on common 2025 rows; no new 2026 model scoring."""
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from threadpoolctl import threadpool_limits
from scripts import research_historical_robustness as h
from scripts.research_phase7 import model,CANDIDATES
VARIANTS=("clock_rain","no_rain","no_rain_pressure","state","pressure")
FROZEN_CANDIDATES={"15":"xgboost","30":"xgboost","60":"lightgbm","direct_hourly_60":"xgboost"}
def matrix(rr,kind):
    if kind not in VARIANTS:raise ValueError("variant")
    out=[]
    for r in rr:
        if kind=="clock_rain":a=r["clock"]+r["state"][-2:]
        elif kind in ("no_rain","no_rain_pressure"):a=r["clock"]+r["state"][:-2]
        else:a=r["clock"]+r["state"]
        if kind in ("pressure","no_rain_pressure"):a=a+r["pressure_raw"]
        out.append(a)
    return np.asarray(out,float)
def summary(rr,p,base):
    y=h.labels(rr,.5)
    if not h.eligible(rr,y):return {"status":"insufficient_support"}
    z=h.group_metrics(rr,.5,p,base)
    for k,v in p.items():
        if k!=base:z["models"][k]["nominal_7d_brier_gain_ci"]=h.paired(y,p[base],v,[r["day"] for r in rr],7)
    return z
def group_response(rr,p):
    # Observed conditional association, not partial dependence or causal effect.
    # Fixed 30-minute pressure-tendency bins, no optimization on selection.
    edges=(-np.inf,-.3,-.1,.1,.3,np.inf)
    x=np.array([r["pressure_raw"][1] for r in rr]);out=[]
    for lo,hi in zip(edges,edges[1:]):
        q,v=h.subset(rr,p,(x>=lo)&(x<hi));y=h.labels(q,.5)
        if not h.eligible(q,y):continue
        out.append({"lower_hPa":float(lo) if np.isfinite(lo) else None,"upper_hPa":float(hi) if np.isfinite(hi) else None,
                    "n":len(q),"events":int(y.sum()),"observed_rate":float(y.mean()),"state_mean":float(v["state"].mean()),"pressure_mean":float(v["pressure"].mean()),"pressure_minus_state_mean":float((v["pressure"]-v["state"]).mean())})
    return out
def worker(data,algorithm):
    out={}
    for key,rr in data.items():
        tr,se,_=h.partition(rr);y=h.labels(tr,.5);sy=h.labels(se,.5)
        if not h.trainable(tr,y) or not h.eligible(se,sy):
            out[key]={"status":"insufficient_support"};continue
        p={}
        for kind in VARIANTS:
            m=model(algorithm);m.fit(matrix(tr,kind),y)
            p[kind]=m.predict_proba(matrix(se,kind))[:,1]
        z={"status":"selection_only","relative_to_state":summary(se,p,"state"),
           "pressure_without_rain":summary(se,{k:p[k] for k in ("no_rain","no_rain_pressure")},"no_rain"),
           "surface_beyond_clock_rain":summary(se,{k:p[k] for k in ("clock_rain","state")},"clock_rain"),
           "subgroups":{},"pressure_response":group_response(se,p)}
        for name in ("dry","wet","DJF","MAM","JJA","SON"):
            mask=np.array([r["dry"] if name=="dry" else not r["dry"] if name=="wet" else h.seasonal(r["month"])==name for r in se],bool)
            rows,probs=h.subset(se,{k:p[k] for k in ("state","pressure")},mask)
            z["subgroups"][name]=h.group_metrics(rows,.5,probs,"state")
        out[key]=z
    return out
def parallel(data):
    with threadpool_limits(limits=1),ThreadPoolExecutor(max_workers=4) as ex:
        jobs={k:ex.submit(worker,data,k) for k in CANDIDATES}
        return {k:v.result() for k,v in jobs.items()}
