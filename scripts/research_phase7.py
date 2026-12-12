"""Phase 7: frozen algorithm candidates and historical diagnostics. No fit or output on future observations."""
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler,SplineTransformer
from sklearn.feature_selection import VarianceThreshold
from sklearn.linear_model import LogisticRegression
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from concurrent.futures import ThreadPoolExecutor
from threadpoolctl import threadpool_limits
from scripts import research_historical_robustness as h
CANDIDATES=("logistic","spline_gam","lightgbm","xgboost")
def model(k):
    if k=="logistic":return make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=h.SEED))
    if k=="spline_gam":return make_pipeline(VarianceThreshold(),SplineTransformer(n_knots=4,degree=3,knots="uniform",extrapolation="constant",include_bias=False),StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=h.SEED))
    if k=="lightgbm":return LGBMClassifier(n_estimators=150,learning_rate=.05,num_leaves=15,max_depth=4,min_child_samples=100,reg_lambda=5,random_state=h.SEED,n_jobs=1,verbosity=-1,deterministic=True,force_col_wise=True)
    if k=="xgboost":return XGBClassifier(n_estimators=150,learning_rate=.05,max_depth=3,min_child_weight=10,reg_lambda=5,subsample=1,colsample_bytree=1,objective="binary:logistic",eval_metric="logloss",tree_method="hist",random_state=h.SEED,n_jobs=1,verbosity=0)
    raise ValueError("candidate")
def compare_algorithm(data,k):
    out={}
    for key,rr in data.items():
        tr,se,_=h.partition(rr);y=h.labels(tr,.5);sy=h.labels(se,.5)
        if not h.trainable(tr,y) or not h.eligible(se,sy):
            out[key]={"status":"insufficient_support"};continue
        m=model(k);m.fit(h.X(tr,"pressure_raw"),y)
        p=m.predict_proba(h.X(se,"pressure_raw"))[:,1]
        out[key]={"status":"selection_only","scores":h.scores(sy,p)}
    return out
def baselines(data):
    out={}
    for key,rr in data.items():
        tr,se,_=h.partition(rr);sy=h.labels(se,.5)
        if not h.eligible(se,sy):continue
        p=h.fit_predict(tr,se,.5,("climatology","persistence","state"))
        if p is not None:out[key]={k:h.scores(sy,v) for k,v in p.items()}
    return out
def choose_candidate(results,key):
    # 2025 selection Brier only; deterministic simpler-model tie break.
    if any(results[k][key]["status"]!="selection_only" for k in CANDIDATES):return None
    return min(CANDIDATES,key=lambda k:(results[k][key]["scores"]["brier"],CANDIDATES.index(k)))
def summarize_selection(data,results):
    refs=baselines(data);out={}
    for key,rr in data.items():
        chosen=choose_candidate(results,key)
        out[key]={"selected":chosen,"baseline_scores":refs.get(key,{}),"candidates":{k:results[k][key] for k in CANDIDATES},"status":"candidate_only_not_frozen"}
    return out
def distribution(data):
    out={}
    for key,rr in data.items():
        z={}
        for stage,rows in zip(("train","selection","test"),h.partition(rr)):
            y=h.labels(rows,.5)
            if not h.eligible(rows,y):z[stage]={"status":"insufficient_support"};continue
            z[stage]={"n":len(rows),"events":int(y.sum()),"rate":float(y.mean()),"seasons":{}}
            for s in ("DJF","MAM","JJA","SON"):
                q=[r for r in rows if h.seasonal(r["month"])==s];v=h.labels(q,.5)
                if h.eligible(q,v):z[stage]["seasons"][s]={"n":len(q),"events":int(v.sum()),"rate":float(v.mean())}
        out[key]=z
    return out
def physical(data):
    # Dry antecedent fixed-clock diagnostic; no event-centered alignment or attribution.
    # Differences of means, no per-event values, no small-cell statistics.
    out={}
    for key,rr in data.items():
        _,_,te=h.partition(rr);te=[r for r in te if r["dry"]];y=h.labels(te,.5)
        if not h.eligible(te,y):out[key]={"status":"insufficient_support"};continue
        v=np.asarray([r["pressure_raw"]+r["pressure_residual"]+r["thermo"] for r in te],float)
        names=["raw_qnh_"+str(w) for w in (15,30,60)]+["residual_qnh_"+str(w) for w in (15,30,60)]+[f"{f}_{w}" for w in (15,30,60) for f in ("T","Td","RH")]
        out[key]={"status":"retrospective_descriptive","n":len(te),"events":int(y.sum()),"event_minus_nonevent_mean":{k:float(x) for k,x in zip(names,v[y==1].mean(axis=0)-v[y==0].mean(axis=0))}}
    return out
def parallel(data):
    # Six tasks on four threads, single-threaded learners, same immutable rows.
    with threadpool_limits(limits=1),ThreadPoolExecutor(max_workers=4) as ex:
        tasks={k:ex.submit(compare_algorithm,data,k) for k in CANDIDATES}
        d=ex.submit(distribution,data);p=ex.submit(physical,data)
        results={k:f.result() for k,f in tasks.items()}
        return {"algorithm_comparison":summarize_selection(data,results),"distribution_shift":d.result(),"physical_diagnostics":p.result()}
