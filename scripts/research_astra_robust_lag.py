"""Lag robustness and development-only loss-block power sensitivity, no row exports."""
import datetime as dt,math,random
from collections import defaultdict
import numpy as np
from scripts import research_historical_robustness as h
from scripts.research_astra_lagged import collect_from_approved_archives
from scripts.research_astra_joint_replay import paired_interval
def support(rows,y):
    return len(rows)>=100 and min(int(y.sum()),len(y)-int(y.sum()))>=20 and len({r["day"] for r,v in zip(rows,y) if v})>=15
def times(rows):
    return [dt.datetime.fromisoformat(r["day"]).replace(tzinfo=dt.timezone(h.WITA))+r["minute"]*h.M for r in rows]
def interval(t,d):
    return {str(k):paired_interval(list(zip(t,d.tolist())),width=k) for k in (7,14,28)}
def sample_power(t,d,y):
    # Preserve the actual within-block dependence, pair weights, and event support.
    # Reuse selection blocks as an empirical sensitivity, not a prospective power guarantee.
    groups=defaultdict(list)
    for j,x in enumerate(t):groups[x.date().toordinal()//7].append(j)
    blocks=[]
    for ix in groups.values():
        dates={t[j].date() for j in ix if y[j]}
        blocks.append((float(d[ix].sum()),len(ix),len(dates),bool(dates)))
    if len(blocks)<8:return {"status":"insufficient_blocks"}
    rng=random.Random(20261213);out=[]
    # Normal lower bound on resampled block means (approximate); use weighted
    # sandwich variance, and recenter to null for empirical false positive check.
    effect=float(d.mean())
    for days in (182,365,548,730):
        for coverage in (1.,.8):
            passed=null=eligible=0
            for _ in range(5000):
                sample=[rng.choice(blocks) for j in range(days//7) if rng.random()<coverage]
                k=len(sample)
                if k<8 or sum(x[2] for x in sample)<40 or sum(x[3] for x in sample)<8:continue
                eligible+=1
                s=sum(x[0] for x in sample);n=sum(x[1] for x in sample);mu=s/n
                se=math.sqrt(k/(k-1)*sum((a-mu*b)**2 for a,b,_,_ in sample))/n
                if se>0:
                    passed+=mu-1.96*se>0
                    null+=mu-effect-1.96*se>0
            out.append(dict(days=days,coverage=coverage,support_fraction=eligible/5000,positive_lower_bound_fraction=passed/5000,null_positive_fraction=null/5000))
    return dict(status="empirical_week_block_sensitivity_not_prospective_power",historical_blocks=len(blocks),historical_gain=effect,scenarios=out)
def analyze(pairs):
    if not pairs:return {"status":"no_pairs"}
    results={};preds=[];sels=[]
    for j,name in enumerate(("zero","lag3")):
        rr=[p[j] for p in pairs];tr,se,_=h.partition(rr);y=h.labels(se,.5)
        p=h.fit_predict(tr,se,.5,("climatology","persistence","state","pressure_raw"))
        if p is None or not support(se,y):return {"status":"insufficient_support"}
        sels.append(se);preds.append(p)
    y=h.labels(sels[0],.5)
    if not np.array_equal(y,h.labels(sels[1],.5)):raise ValueError("target mismatch")
    t=times(sels[0]);masks={"all":np.ones(len(y),bool),"dry_both":np.array([a["dry"] and b["dry"] for a,b in zip(*sels)]),"wet_both":np.array([not a["dry"] and not b["dry"] for a,b in zip(*sels)])}
    for k,mask in masks.items():
        idx=np.flatnonzero(mask);r=[sels[1][i] for i in idx];yy=y[mask]
        if not support(r,yy):results[k]={"status":"insufficient_support"};continue
        tt=[t[i] for i in idx];z={}
        for j,name in enumerate(("zero","lag3")):
            p={key:v[mask] for key,v in preds[j].items()}
            z[name]=h.group_metrics(r,.5,p,"state")
            z[name]["pressure_gain_intervals"]=interval(tt,(p["state"]-yy)**2-(p["pressure_raw"]-yy)**2)
        z["zero_minus_lag_pressure_loss_intervals"]=interval(tt,(preds[0]["pressure_raw"][mask]-yy)**2-(preds[1]["pressure_raw"][mask]-yy)**2)
        results[k]=z
    d=(preds[1]["state"]-y)**2-(preds[1]["pressure_raw"]-y)**2
    return dict(status="selection_development_only",subgroups=results,power=sample_power(t,d,y))
def execute(w):
    data,qc=collect_from_approved_archives(w/"drive",w/"release",w/"checkpoint.db.zst")
    return dict(schema="wawp-lag-robustness-development-v1",scope="2025_train_selection_only",receipt_verified=False,qc=qc,results={k:analyze(v) for k,v in data.items()},locked_atmospheric_pairs_accessed=0,notes=["Dry and wet masks use BOTH lag states; common rows, no future-label routing","7/14/28-day uncertainty, insufficient blocks withheld","Power uses resampled selection-week blocks, not independent storm episodes or seasonal replication; no stopping-rule activation"])
