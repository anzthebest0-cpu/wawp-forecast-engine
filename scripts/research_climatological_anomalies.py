"""Phase 5C: fixed historical tendency anomalies; aggregate research only."""
from __future__ import annotations
import argparse, collections, datetime as dt, json, math
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import average_precision_score, roc_auc_score
from scripts.research_meteorological_signatures import (
    CORE, WINDOWS, WITA, eligible_label, iter_observed_days, load_hourly,
    split, tendencies, clock_features, baseline, choose_threshold, metrics, direction_ok,
)
MIN_REF_DAYS=20
N_STATE=len(CORE)
P_IDX=[i*N_STATE+CORE.index("QNH") for i in range(len(WINDOWS))]
MODELS=("state","raw","anomaly","pressure_raw","pressure_anomaly")
SEED=20261211

def collect(drive,release,hourly):
    issues=[]; boundaries={}; previous={}; previous_era=None
    for day,rows,era in iter_observed_days(drive,release):
        if not rows:
            previous={};previous_era=None;continue
        for minute in range(0,1440,60):
            current=rows.get(minute,{})
            if not current:continue
            t=dt.datetime.combine(day,dt.time())+dt.timedelta(minutes=minute)
            boundaries[t]=current.get("RA")
            state=[current.get(f) for f in CORE[:-1]]
            state.append(state[0]-state[1] if state[0] is not None and state[1] is not None else None)
            changes=[]
            for w in WINDOWS:
                k=minute-w
                old=rows.get(k,{}) if k>=0 else previous.get(k+1440,{}) if previous_era==era else {}
                vals=tendencies(current,old,era)
                changes.extend(vals.get(f) for f in CORE)
            issues.append((t,era,state,changes))
        previous,previous_era=rows,era
    refs=[]; labeled=[];counts=collections.Counter()
    for t,era,state,changes in issues:
        local=t+WITA;group=split(t)
        # Reference eligibility depends only on observed past, not future target/QC.
        past=[t+dt.timedelta(hours=k) for k in (-2,-1,0)]
        dry=all(hourly.get(h,(None,None))[0]==0 and boundaries.get(h)==0 for h in past)
        valid=all(x is not None and math.isfinite(x) for x in state+changes)
        r={"split":group,"era":era,"month":local.month,"hour":local.hour,
           "day":local.date().isoformat(),"state":state,"raw":changes}
        if dry and valid:refs.append(r)
        label=eligible_label(t,hourly,boundaries)
        if label is None:continue
        y,rain=label
        counts[group+"_eligible"]+=1;counts[group+"_eligible_events"]+=y
        if valid:labeled.append({**r,"y":y,"light":int(0<rain<1.5)})
    return refs,labeled,dict(counts)

def key(row,mode,level):
    era=row["era"] if mode=="same_header" else "pooled"
    return (era,row["month"] if level=="month_hour" else 0,row["hour"])

def fit_reference(rows,mode):
    bins=collections.defaultdict(list)
    for r in rows:
        for level in ("month_hour","hour"):
            bins[key(r,mode,level)].append(r)
    out={}
    for k,rs in bins.items():
        n=len({r["day"] for r in rs})
        if n>=MIN_REF_DAYS:
            out[k]=(np.median(np.array([r["raw"] for r in rs]),axis=0),n)
    return out

def apply_reference(rows,ref,mode):
    out=[];counts=collections.Counter()
    for r in rows:
        for level in ("month_hour","hour"):
            hit=ref.get(key(r,mode,level))
            if hit is not None:
                center,n=hit
                out.append({**r,"anomaly":(np.asarray(r["raw"])-center).tolist(),"ref_level":level})
                counts[level]+=1;counts[level+"_events"]+=r["y"];break
        else:
            counts["unavailable"]+=1;counts["unavailable_events"]+=r["y"]
    return out,dict(counts)

def design(rows,kind):
    result=[]
    for r in rows:
        x=clock_features(r["month"],r["hour"])+r["state"]
        if kind in ("raw","anomaly"):x+=r[kind]
        elif kind.startswith("pressure_"):
            a=r[kind.removeprefix("pressure_")]
            x+=[a[j] for j in P_IDX]
        result.append(x)
    return np.asarray(result)

def support(rows):
    return {"samples":len(rows),"positives":sum(r["y"] for r in rows),
            "positive_days":len({r["day"] for r in rows if r["y"]}),
            "headers":dict(collections.Counter(r["era"] for r in rows))}

def reliability(y,p):
    edges=[0,.005,.01,.02,.05,.075,.1,.2,1.00000001]
    out=[]
    for lo,hi in zip(edges,edges[1:]):
        m=(p>=lo)&(p<hi);n=int(m.sum())
        if n:out.append({"lo":lo,"hi":min(hi,1),"n":n,"events":int(y[m].sum()),
                         "mean_probability":float(p[m].mean()),"event_frequency":float(y[m].mean())})
    return out

def paired_block(y,a,b,dates,width):
    # Nonoverlapping calendar blocks with fixed origin, include all available
    # issues in each sampled block. Positive Brier difference favors b.
    if len({d for d,v in zip(dates,y) if v})<20:return None
    groups=collections.defaultdict(list)
    for i,d in enumerate(dates):
        groups[dt.date.fromisoformat(d).toordinal()//width].append(i)
    if len(groups)<8:return None
    blocks=[np.array(v) for v in groups.values()]
    if sum(bool(y[v].sum()) for v in blocks)<8:return None
    rng=np.random.default_rng(SEED+width);values=[]
    for _ in range(500):
        ix=np.concatenate([blocks[i] for i in rng.integers(0,len(blocks),len(blocks))])
        yy=y[ix];aa=a[ix];bb=b[ix]
        if 0<yy.sum()<len(yy):
            values.append([np.mean((aa-yy)**2-(bb-yy)**2),
                           average_precision_score(yy,bb)-average_precision_score(yy,aa),
                           roc_auc_score(yy,bb)-roc_auc_score(yy,aa)])
    if len(values)<400:return None
    q=np.quantile(values,[.025,.975],axis=0)
    return {"blocks":len(blocks),"positive_blocks":sum(bool(y[v].sum()) for v in blocks),
            "replicates":len(values),"brier_gain":[float(x) for x in q[:,0]],
            "ap_gain":[float(x) for x in q[:,1]],"auc_gain":[float(x) for x in q[:,2]]}

def experiment(refs,rows,mode,train_stages,selection_stage):
    rr=[r for r in refs if r["split"] in train_stages]
    ref=fit_reference(rr,mode)
    tr=[r for r in rows if r["split"] in train_stages]
    sel=[r for r in rows if r["split"]==selection_stage] if selection_stage else []
    te=[r for r in rows if r["split"]=="test"]
    # Strict scenario: explicitly restrict all model fits to headers seen in test?
    # Never inspect test distribution to choose training subset: declared 2025
    # training only; same-header reference is a hard eligibility gate.
    train,tc=apply_reference(tr,ref,mode)
    selection,sc=apply_reference(sel,ref,mode)
    test,ec=apply_reference(te,ref,mode)
    out={"status":"insufficient_support","reference_mode":mode,"train_stages":list(train_stages),
         "reference_rows":len(rr),"reference_bins":len(ref),
         "reference_coverage":{"train":tc,"selection":sc,"test":ec},
         "support_before_reference":{k:support(v) for k,v in (("train",tr),("selection",sel),("test",te))},
         "support":{k:support(v) for k,v in (("train",train),("selection",selection),("test",test))}}
    if len(train)<100 or sum(r["y"] for r in train)<50 or not test or not sum(r["y"] for r in test):return out
    y=np.array([r["y"] for r in train])
    if len(set(y))<2:return out
    models={}
    for k in MODELS:
        m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=2000))
        m.fit(design(train,k),y);models[k]=m
    def predictions(rs):
        return {"climatology":baseline(train,rs),
                **{k:m.predict_proba(design(rs,k))[:,1] for k,m in models.items()}}
    thresholds={k:None for k in ("climatology",)+MODELS}
    if selection:
        sy=[r["y"] for r in selection];sd=[r["day"] for r in selection]
        sp=predictions(selection)
        thresholds={k:choose_threshold(sy,p,sd) for k,p in sp.items()}
        out["selection"]={k:metrics(sy,p,sd,thresholds[k]) for k,p in sp.items()}
    tp=predictions(test);ty=np.asarray([r["y"] for r in test]);td=[r["day"] for r in test]
    out.update(status="retrospective_only",test={k:metrics(ty,p,td,thresholds[k]) for k,p in tp.items()},
               reliability={k:reliability(ty,p) for k,p in tp.items()})
    pairs=(("raw","anomaly"),("pressure_raw","pressure_anomaly"),("state","pressure_anomaly"),("state","raw"),("state","anomaly"))
    out["paired_test"]={}
    for a,b in pairs:
        pa,pb=tp[a],tp[b]
        pair={"brier_gain":float(np.mean((pa-ty)**2-(pb-ty)**2))}
        if 0<ty.sum()<len(ty):
            pair.update(ap_gain=float(average_precision_score(ty,pb)-average_precision_score(ty,pa)),
                        auc_gain=float(roc_auc_score(ty,pb)-roc_auc_score(ty,pa)))
            pair["block_7day"]=paired_block(ty,pa,pb,td,7)
            pair["block_14day"]=paired_block(ty,pa,pb,td,14)
        out["paired_test"][a+"_to_"+b]=pair
    return out

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    refs,rows,counts=collect(a.drive,a.release,load_hourly(a.drive,a.release,a.checkpoint))
    result={"schema":"wawp-phase5c-anomaly-v1","status":"research_only_no_promotion","coverage":counts,
            "experiments":{
                "pooled_development_transfer":experiment(refs,rows,"pooled",("development",),"selection"),
                "strict_development_reference":experiment(refs,rows,"same_header",("development",),"selection"),
                "same_header_2025_sensitivity":experiment([r for r in refs if direction_ok(r["era"])],[r for r in rows if direction_ok(r["era"])],"same_header",("selection",),None)},
            "notes":["Reference uses only three preceding observed dry hours, exact past endpoints and complete core variables; no future rain outcome required. Median month/hour reference from training only, >=20 distinct dates; fallback hour-only in same reference mode, otherwise withhold.",
                     "Pooled reference ignores header differences for exploratory transfer; strict development does not fall back to other headers. Separate 2025-only explicit-degree-header sensitivity changes training period and withholds thresholds (no independent selection set); not directly comparable to primary.",
                     "All model comparisons within each experiment use identical reference-eligible complete cases. Light rain is negative for >=1.5 mm next-hour outcome, consistent with 5A.",
                     "Frozen logistic C=1; state, raw 30 tendencies, centered 30 tendencies, pressure-only 5 raw or centered tendencies, month/hour baseline. No direction/gust, feature selection or tuning on test.",
                     "Nominal 7/14-day paired block intervals for Brier/AP/AUC gains, minimum 20 positive dates and 8 positive blocks; exploratory, multiple comparisons and storm dependence remain. 2026 already inspected, no prospective validation. No production changes."]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps({"schema":result["schema"],"coverage":counts,
          "experiments":{k:{x:y for x,y in v.items() if x!="reliability"} for k,v in result["experiments"].items()}},allow_nan=False),flush=True)

if __name__=="__main__":main()
