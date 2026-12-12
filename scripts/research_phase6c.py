"""Retrospective Phase 6C, fixed choices before rerun; no operational promotion."""
import datetime as dt
import numpy as np
from scipy.special import expit,logit
from scipy.optimize import brentq
from scripts import research_historical_robustness as h
from concurrent.futures import ThreadPoolExecutor
from threadpoolctl import threadpool_limits
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

def report(rr,p,base):
    return h.group_metrics(rr,.5,p,base,True)

def onset(data):
    out={}
    for key,rr in data.items():
        tr,se,te=h.partition(rr)
        # Refit on causal dry-antecedent population; no claim of exact onset.
        tr=[r for r in tr if r["dry"]];te=[r for r in te if r["dry"]]
        p=h.fit_predict(tr,te,.5,("climatology","state","pressure_raw","pressure_residual"))
        out[key]=report(te,p,"state") if p is not None else {"status":"insufficient_training"}
    return out

def intercept(p,y):
    # Fixed slope=1; solve Bernoulli intercept equation on selection only.
    z=logit(np.clip(p,1e-7,1-1e-7))
    if not 0<y.sum()<len(y):raise ValueError("selection has one class")
    return float(brentq(lambda a:np.mean(expit(z+a))-np.mean(y),-40,40))
def apply_intercept(p,a):return expit(logit(np.clip(p,1e-7,1-1e-7))+a)
def recalibration(data):
    out={}
    for key,rr in data.items():
        tr,se,te=h.partition(rr);sy=h.labels(se,.5);ty=h.labels(te,.5)
        if not h.eligible(se,sy) or not h.eligible(te,ty):
            out[key]={"status":"insufficient_support"};continue
        p=h.fit_predict(tr,se+te,.5,("state","pressure_raw","pressure_residual","wind","thermo"))
        if p is None:out[key]={"status":"insufficient_training"};continue
        raw={k:v[len(se):] for k,v in p.items()}
        cal={k:apply_intercept(v[len(se):],intercept(v[:len(se)],sy)) for k,v in p.items()}
        out[key]={"raw":report(te,raw,"state"),"calibrated":report(te,cal,"state"),
                  "calibration_only":{k:report(te,{"uncalibrated":raw[k],"recalibrated":cal[k]},"uncalibrated") for k in raw}}
    return out

def interaction_design(rr,kind):
    z=[]
    for r in rr:
        a=r["clock"]+r["state"]
        if kind!="state":a=a+r["pressure_raw"]+r["thermo"]
        if kind=="interaction":
            # Three prespecified 30-min products, no outcome-dependent feature search.
            a=a+[r["pressure_raw"][1]*r["thermo"][3+j] for j in range(3)]
        z.append(a)
    return np.asarray(z,float)
def interactions(data):
    out={}
    for key,rr in data.items():
        tr,se,te=h.partition(rr);y=h.labels(tr,.5)
        if not h.trainable(tr,y) or not h.eligible(te,h.labels(te,.5)):
            out[key]={"status":"insufficient_support"};continue
        p={}
        for kind in ("state","additive","interaction"):
            m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=h.SEED))
            m.fit(interaction_design(tr,kind),y)
            p[kind]=m.predict_proba(interaction_design(te,kind))[:,1]
        out[key]={"versus_state":report(te,p,"state"),"incremental_interactions":report(te,{k:p[k] for k in ("additive","interaction")},"additive")}
    return out

def issue_time(r):return dt.datetime.fromisoformat(r["day"])+dt.timedelta(minutes=r["minute"])
def pre_split(rr):
    cut=dt.datetime(2025,7,1);end=dt.datetime(2025,10,1)
    pre=[r for r in rr if r["stage"]=="train" and h.exposure(r)=="pre_obstructed"]
    return ([r for r in pre if issue_time(r)+dt.timedelta(minutes=60)<cut],
            [r for r in pre if issue_time(r)-dt.timedelta(minutes=64)>=cut and issue_time(r)+dt.timedelta(minutes=60)<end])
def wind(data):
    out={}
    for key,rr in data.items():
        tr,_,te=h.partition(rr);early,late=pre_split(rr);post=[r for r in te if h.exposure(r)=="post_improved_reported"]
        result={}
        for name,a,b in (("pre_early_to_pre_late",early,late),("pre_full_to_post",tr,post)):
            p=h.fit_predict(a,b,.5,("state","wind","pressure_raw"))
            if p is None:result[name]={"status":"insufficient_training_or_test"};continue
            result[name]={"overall":report(b,p,"state")}
            # Same fitted model within supported seasons; report only supported groups.
            for season in ("DJF","MAM","JJA","SON"):
                mask=np.array([h.seasonal(r["month"])==season for r in b],bool)
                rows,probs=h.subset(b,p,mask)
                g=h.group_metrics(rows,.5,probs,"state")
                if g["status"]=="exploratory":result[name][season]=g
        out[key]=result
    return out

WORKERS={"dry_antecedent":onset,"intercept_recalibration":recalibration,"pressure_thermo_interaction":interactions,"wind_temporal_sensitivity":wind}
def parallel(data):
    with threadpool_limits(limits=1),ThreadPoolExecutor(max_workers=4) as ex:
        tasks={k:ex.submit(fn,data) for k,fn in WORKERS.items()}
        return {k:f.result() for k,f in tasks.items()}
