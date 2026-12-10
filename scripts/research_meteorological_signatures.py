"""Phase 5A: historical tendency climatology and strictly retrospective rain experiment.
Read only existing sources. Output aggregate statistics; no operational artifacts.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import average_precision_score, roc_auc_score

from scripts.audit_full_minute_archive import DAY,HOUR,days,index,sha,read_day,checkpoint_rain,original_hourly

WINDOWS=(5,15,30,60,120)
CORE=("T","Td","RH","QNH","WS","spread")
THRESHOLDS=(.01,.02,.03,.05,.075,.1,.15,.2,.3,.4,.5)
WITA=dt.timedelta(hours=8)

def split(t):
    y=(t+WITA).year
    return "development" if y<=2024 else "selection" if y==2025 else "test"

def direction_ok(era):
    return "|kt,deg,kt,deg," in era

def tendencies(current,old,era):
    out={}
    for f in CORE[:-1]:
        a,b=current.get(f),old.get(f)
        if a is not None and b is not None:out[f]=a-b
    if all(r.get(f) is not None for r in (current,old) for f in ("T","Td")):
        out["spread"]=(current["T"]-current["Td"])-(old["T"]-old["Td"])
    if direction_ok(era) and all(r.get("WS",0) is not None and r.get("WS",0)>=2 and r.get("WD") is not None for r in (current,old)):
        out["WDabs"]=abs((current["WD"]-old["WD"]+180)%360-180)
    return out

def load_hourly(drive,release,checkpoint):
    dm,rm=index(drive,HOUR),index(release,HOUR)
    months={**rm,**dm}
    hourly={t:(v,"checkpoint_legacy") for t,v in checkpoint_rain(checkpoint).items() if t.strftime("%Y%m") not in months}
    for path in months.values():
        hourly.update({t:(v,"original_hourly") for t,v in original_hourly(path).items()})
    return hourly

def iter_observed_days(drive,release):
    dm,rm=index(drive,DAY),index(release,DAY)
    for day in days():
        key=day.strftime("%Y%m%d")
        path=dm.get(key) or rm.get(key)
        if path is None or (key in dm and key in rm and sha(dm[key])!=sha(rm[key])):
            yield day,{},None;continue
        try: row,_,era,accepted=read_day(path,day)
        except UnicodeError: row,era,accepted={},None,False
        yield day,row if accepted else {},era if accepted else None

def eligible_label(t,hourly,boundaries):
    """Next one-hour interval ending t+1h; previous three intervals dry.
    All four labels cross-checked with the rolling-minute snapshot at each
    exact boundary. Future target QC is for evaluation only, never a feature.
    """
    times=[t+dt.timedelta(hours=k) for k in (-2,-1,0,1)]
    if split(t)!=split(times[-1]):return None
    values=[]
    for h in times:
        a=hourly.get(h,(None,None))[0];b=boundaries.get(h)
        if a is None or b is None or abs(a-b)>.05:return None
        values.append(a)
    if any(x!=0 for x in values[:3]):return None
    return int(values[-1]>=1.5), values[-1]

def clock_features(month,hour):
    return [math.sin(2*math.pi*(month-1)/12),math.cos(2*math.pi*(month-1)/12),
            math.sin(2*math.pi*hour/24),math.cos(2*math.pi*hour/24)]

def groups_summary(records,keys):
    """Numeric quantiles with explicit number of independent local dates."""
    if not records:return []
    df=pd.DataFrame(records)
    g=df.groupby(keys,sort=True,observed=True)
    n=g.size().rename("samples")
    distinct=g["day"].nunique().rename("days")
    quant=g["value"].quantile([.05,.25,.5,.75,.95]).unstack()
    quant.columns=["q05","q25","q50","q75","q95"]
    result=pd.concat([n,distinct,quant],axis=1).reset_index()
    result=result[result.days>=20]
    return json.loads(result.round(4).to_json(orient="records"))

def collect(drive,release,hourly):
    # Per-group aggregate input remains ephemeral, no original rows exported.
    # 15-min grid for tendency distributions; fixed UTC hours for next-hour target.
    climo=[];wind=[];issues=[];boundaries={};previous={};previous_era=None;counts=collections.Counter()
    for day,rows,era in iter_observed_days(drive,release):
        if not rows:
            previous={};previous_era=None;continue
        counts["accepted_files"]+=1
        for minute in range(0,1440,15):
            t=dt.datetime.combine(day,dt.time())+dt.timedelta(minutes=minute)
            local=t+WITA;group=split(t);current=rows.get(minute,{})
            if not current:continue
            rain=current.get("RA")
            regime="unknown" if rain is None else "dry_previous_hour" if rain==0 else "wet_previous_hour"
            base={"split":group,"era":era,"month":local.month,"hour":local.hour,"day":str(local.date())}
            features={}
            for w in WINDOWS:
                k=minute-w
                old=rows.get(k,{}) if k>=0 else previous.get(k+1440,{}) if previous_era==era else {}
                for f,val in tendencies(current,old,era).items():
                    climo.append({**base,"regime":regime,"window":w,"field":f,"value":val})
                    features[f+"_"+str(w)]=val
            if direction_ok(era) and current.get("WS") is not None and current.get("WD") is not None:
                s,d=current["WS"],current["WD"]
                wind.append({**base,"regime":regime,"west":int(s>=2 and 225<=d<=315),
                             "east":int(s>=2 and 45<=d<=135),"speed":s})
            if minute%60==0:
                boundaries[t]=rain
                # Current states and exact past endpoint changes only.
                state={f:current.get(f) for f in CORE[:-1]}
                state["spread"]=state["T"]-state["Td"] if state["T"] is not None and state["Td"] is not None else None
                issues.append((t,base,state,features))
        previous,previous_era=rows,era
    labels=[]
    for t,base,state,features in issues:
        label=eligible_label(t,hourly,boundaries)
        if label is None:continue
        y,rain=label;counts["eligible_"+base["split"]]+=1
        counts["positive_"+base["split"]]+=y
        # All candidate comparisons use identical complete rows. Legacy WD and
        # gust deliberately excluded. Same-era endpoints required across days.
        cols=[state[f] for f in CORE]+[features.get(f+"_"+str(w)) for w in WINDOWS for f in CORE]
        if not all(x is not None and math.isfinite(x) for x in cols):continue
        labels.append({**base,"y":y,"light":int(0<rain<1.5),"x":cols})
    return climo,wind,labels,dict(counts)

def wind_summary(records):
    if not records:return []
    df=pd.DataFrame(records)
    groups=["split","era","month","hour","regime"]
    result=df.groupby(groups,observed=True).agg(samples=("west","size"),days=("day","nunique"),west_frequency=("west","mean"),east_frequency=("east","mean"),mean_speed_kt=("speed","mean")).reset_index()
    return json.loads(result[result.days>=20].round(4).to_json(orient="records"))

def metrics(y,p,days,threshold=None):
    y=np.asarray(y);p=np.asarray(p)
    n=len(y);pos=int(y.sum())
    out={"samples":n,"positive":pos,"days":len(set(days)),"positive_days":len({d for d,v in zip(days,y) if v}),"brier":float(np.mean((p-y)**2)) if n else None}
    if 0<pos<n:
        out.update(ap=float(average_precision_score(y,p)),auc=float(roc_auc_score(y,p)))
    if threshold is not None:
        flag=p>=threshold
        h=int(np.sum(flag&(y==1)));f=int(np.sum(flag&(y==0)));m=pos-h
        out.update(threshold=threshold,hits=h,false_alarms=f,misses=m,pod=h/pos if pos else None,far=f/(h+f) if h+f else None,csi=h/(h+f+m) if h+f+m else None)
    return out

def baseline(train,query):
    overall=(sum(r["y"] for r in train)+.5)/(len(train)+1)
    bins=collections.defaultdict(lambda:[0,0])
    for r in train:
        b=bins[(r["month"],r["hour"])];b[0]+=r["y"];b[1]+=1
    return np.array([(bins[(r["month"],r["hour"])][0]+20*overall)/(bins[(r["month"],r["hour"])][1]+20) for r in query])

def matrix(rows,kind):
    result=[]
    for r in rows:
        clock=clock_features(r["month"],r["hour"])
        # clock+state and clock+state+tendency isolate incremental value.
        x=r["x"][:len(CORE)] if kind=="state" else r["x"]
        result.append(clock+x)
    return np.asarray(result)

def choose_threshold(y,p,dates):
    if sum(y)<20 or len({d for d,v in zip(dates,y) if v})<15:return None
    scores=[(metrics(y,p,dates,t)["csi"],t) for t in THRESHOLDS]
    return max(scores,key=lambda x:(x[0],x[1]))[1]

def paired_day_ci(y,a,b,dates):
    # Positive means candidate has smaller Brier score. Resample complete local
    # dates, not minute rows; no confidence interval if event support too small.
    if len({d for d,v in zip(dates,y) if v})<20:return None
    buckets=collections.defaultdict(list)
    for d,v,p,q in zip(dates,y,a,b):buckets[d].append((p-v)**2-(q-v)**2)
    sums=np.array([sum(x) for x in buckets.values()]);sizes=np.array([len(x) for x in buckets.values()])
    rng=np.random.default_rng(20261210)
    vals=[]
    for _ in range(500):
        idx=rng.integers(0,len(sums),size=len(sums));vals.append(float(sums[idx].sum()/sizes[idx].sum()))
    return [float(x) for x in np.quantile(vals,[.025,.975])]

def experiment(rows):
    train=[r for r in rows if r["split"]=="development"]
    selection=[r for r in rows if r["split"]=="selection"]
    test=[r for r in rows if r["split"]=="test"]
    def support(r):return {"samples":len(r),"positives":sum(x["y"] for x in r),"positive_days":len({x["day"] for x in r if x["y"]})}
    out={"support":{k:support(v) for k,v in (("development",train),("selection",selection),("test",test))},"status":"insufficient_support"}
    if len(train)<100 or sum(r["y"] for r in train)<50 or not selection or not test or len({r["y"] for r in train})<2:return out
    y=np.array([r["y"] for r in train])
    models={}
    for k in ("state","tendency"):
        model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=2000))
        model.fit(matrix(train,k),y);models[k]=model
    def predictions(r):
        return {"climatology":baseline(train,r),**{k:m.predict_proba(matrix(r,k))[:,1] for k,m in models.items()}}
    sel=predictions(selection);sy=[r["y"] for r in selection];sd=[r["day"] for r in selection]
    thresholds={k:choose_threshold(sy,p,sd) for k,p in sel.items()}
    # Freeze model fits and thresholds before evaluating 2026. Do not refit
    # with selection or test data. All candidates reported, no winner promotion.
    tp=predictions(test);ty=[r["y"] for r in test];td=[r["day"] for r in test]
    out.update(status="retrospective_only",selection={k:metrics(sy,p,sd,thresholds[k]) for k,p in sel.items()},
               test={k:metrics(ty,p,td,thresholds[k]) for k,p in tp.items()},
               test_brier_improvement_ci={k:paired_day_ci(ty,tp["climatology"],p,td) for k,p in tp.items() if k!="climatology"},
               incremental_tendency_brier_ci=paired_day_ci(ty,tp["state"],tp["tendency"],td))
    # Era-specific test diagnostics, even for unseen sensor configurations.
    out["test_by_era"]={}
    for era in sorted({r["era"] for r in test}):
        mask=np.array([r["era"]==era for r in test]);yy=np.array(ty)[mask];dd=np.array(td)[mask]
        out["test_by_era"][era]={k:metrics(yy,p[mask],dd,thresholds[k]) for k,p in tp.items()}
    return out

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    hourly=load_hourly(a.drive,a.release,a.checkpoint)
    climo,wind,labels,counts=collect(a.drive,a.release,hourly)
    # Reduce peak memory: aggregate each window before concatenating outputs.
    climo_df=pd.DataFrame(climo);del climo
    group_keys=["split","era","month","hour","regime","window","field"]
    summaries=[]
    for w,frame in climo_df.groupby("window",sort=True):
        summaries.extend(groups_summary(frame.to_dict("records"),group_keys))
    del climo_df
    result={"schema":"wawp-signature-phase5a-v1","status":"research_only_no_promotion","coverage":counts,
            "tendencies":summaries,"wind_sectors":wind_summary(wind),
            "rain_experiment":experiment(labels),
            "notes":["15-minute sampled exact endpoint changes; bins require 20 distinct WITA dates; no interpolation or cross-era endpoints.",
                     "WD absolute shortest circular change and sectors only for explicit degree headers; direction reference and onshore attribution unverified.",
                     "Rain label next interval >=1.5 mm, previous 3 exact hours zero, all four minute/hour boundaries agree. Light rain is negative for this threshold.",
                     "Pooled thermodynamic and wind-speed transfer across sensor eras is exploratory; no sensor homogeneity assumption or operational thresholds.",
                     "Development through 2024, 2025 threshold selection, 2026 previously inspected retrospective test. No independent prospective claim. No gust/TSRA inference."]}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("tendencies","wind_sectors")},allow_nan=False),flush=True)
    print("Aggregate tendency bins:",len(summaries),"wind bins:",len(result["wind_sectors"]),flush=True)

if __name__=="__main__":main()
