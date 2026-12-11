"""Phase 5D1a: paired overlap gate and frozen local baseline, research only."""
from __future__ import annotations
import argparse, collections, datetime as dt, json, math, zipfile
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, average_precision_score
from src.archive_single_runs import verify_bundle
from src.model_acquisition import FIELDS
from scripts.audit_multiscale_archive import START, END, UTC
from scripts.research_meteorological_signatures import WITA, direction_ok, load_hourly, metrics
from scripts.research_climatological_anomalies import collect, fit_reference, apply_reference, design, support

MODELS=("GFS_GLOBAL","ECMWF_IFS_9KM","UKMO_GLOBAL_10KM")
MOIST=("dew_point_2m","relative_humidity_2m")
INST=("cape","convective_inhibition")
RAIN="precipitation"
MIN_TRAIN_EVENTS=50
MIN_TEST_EVENTS=20
CUT="2026-09-01"

def issue(r):
    return (dt.datetime.fromisoformat(r["day"])+dt.timedelta(hours=r["hour"])-WITA).replace(tzinfo=UTC)

def expected_cycle(t,lag):
    cutoff=t-dt.timedelta(hours=lag)
    return cutoff.replace(hour=12 if cutoff.hour>=12 else 0,minute=0,second=0,microsecond=0)

def archive(folder):
    found={};conflicts=set();n=0
    for p in sorted(folder.glob("single-runs-*.zip")):
        manifest=verify_bundle(p);n+=1
        with zipfile.ZipFile(p) as z:
            for r in manifest["records"]:
                if r["status"]!="accepted" or r["model"] not in MODELS:continue
                k=(r["model"],dt.datetime.fromisoformat(r["initialization_utc"]))
                if k in conflicts:continue
                if k in found:
                    if found[k][0]["sha256"]!=r["sha256"]:
                        del found[k];conflicts.add(k)
                    continue
                found[k]=(r,json.loads(z.read(r["member"])))
    return found,{"verified_bundles":n,"accepted_target_runs":len(found),"conflicts":len(conflicts)}

def values(r,t,lag,model,records):
    cycle=expected_cycle(t,lag)
    item=records.get((model,cycle))
    if item is None:return {},False
    m,h=item;a=h["hourly"];lead=int((t-cycle).total_seconds()/3600);out={}
    fields=MOIST+INST+("boundary_layer_height",RAIN)
    for f in fields:
        idx=lead+int(f==RAIN);v=a.get(f,[])
        if f in m["unit_issues"] or h["hourly_units"].get(f)!=FIELDS[f][1] or idx>=len(v):continue
        x=v[idx]
        if not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x):continue
        if f in ("cape","boundary_layer_height",RAIN) and x<0:continue
        if f=="relative_humidity_2m" and not 0<=x<=100:continue
        out[f]=float(x)
    return out,True

def counts(rows):
    return {"samples":len(rows),"events":sum(r["y"] for r in rows),
            "event_days":len({r["day"] for r in rows if r["y"]}),
            "days":len({r["day"] for r in rows})}

def period_counts(rows):
    return {"all":counts(rows),"early":counts([r for r in rows if r["day"]<CUT]),
            "late":counts([r for r in rows if r["day"]>=CUT]),
            "monthly":{m:counts([r for r in rows if r["day"][:7]==m]) for m in sorted({r["day"][:7] for r in rows})}}

def gate(rows):
    early=[r for r in rows if r["day"]<CUT];late=[r for r in rows if r["day"]>=CUT]
    a,b=counts(early),counts(late)
    ok=a["events"]>=MIN_TRAIN_EVENTS and a["event_days"]>=40 and b["events"]>=MIN_TEST_EVENTS and b["event_days"]>=15
    return {"status":"eligible_for_separate_prespecified_fit" if ok else "insufficient_event_support",
            "minimum_train_events":MIN_TRAIN_EVENTS,"minimum_train_event_days":40,
            "minimum_test_events":MIN_TEST_EVENTS,"minimum_test_event_days":15,"early":a,"late":b}

def deterministic(y,rain):
    # raw forecast amount, not calibrated probability; no Brier score.
    y=np.asarray(y);rain=np.asarray(rain);flag=rain>=1.5
    h=int(np.sum(flag&(y==1)));f=int(np.sum(flag&(y==0)));m=int(np.sum(~flag&(y==1)))
    return {"threshold_mm":1.5,"hits":h,"false_alarms":f,"misses":m,
            "pod":h/(h+m) if h+m else None,"far":f/(h+f) if h+f else None,
            "csi":h/(h+f+m) if h+f+m else None}

def frozen_models(train):
    if sum(r["y"] for r in train)<50:return {}
    y=np.asarray([r["y"] for r in train]);out={}
    for k in ("state","pressure_anomaly"):
        m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=2000))
        m.fit(design(train,k),y);out[k]=m
    return out

def evaluate(rows,models,fields):
    result={"support":period_counts(rows),"fit_gate":gate(rows)}
    if not rows:return result
    y=np.asarray([r["y"] for r in rows]);dates=[r["day"] for r in rows]
    result["frozen_2025_local"]={k:metrics(y,m.predict_proba(design(rows,k))[:,1],dates) for k,m in models.items()}
    if RAIN in fields:result["raw_nwp_rain"]=deterministic(y,[r["nwp"][RAIN] for r in rows])
    if sum(y)>=10 and sum(y)<len(y):
        # Rank diagnostics use raw signed predictor, not calibrated forecast.
        result["univariate_rank"]={f:{"auc_increasing":float(roc_auc_score(y,[r["nwp"][f] for r in rows])),
                            "event_median":float(np.median([r["nwp"][f] for r in rows if r["y"]])),
                            "negative_median":float(np.median([r["nwp"][f] for r in rows if not r["y"]]))}
                         for f in fields}
        if RAIN in fields:
            result["raw_nwp_rain"]["ap_amount_rank"]=float(average_precision_score(y,[r["nwp"][RAIN] for r in rows]))
    return result

def run(refs,rows,records):
    reference=fit_reference([r for r in refs if r["split"]=="selection" and direction_ok(r["era"])],"same_header")
    train,tc=apply_reference([r for r in rows if r["split"]=="selection" and direction_ok(r["era"])],reference,"same_header")
    models=frozen_models(train)
    potential=[r for r in rows if r["split"]=="test" and direction_ok(r["era"]) and START<=issue(r)<=END]
    local,lc=apply_reference(potential,reference,"same_header")
    out={"local_training":support(train),"reference_coverage":{"training":tc,"overlap":lc},
         "local_before_reference":period_counts(potential),"local_after_reference":period_counts(local),"experiments":{}}
    for model in MODELS:
        fields=MOIST+INST+(("boundary_layer_height",) if model!="UKMO_GLOBAL_10KM" else ())+(RAIN,)
        for lag in (6,12):
            paired=[];cycle_rows=[];individual={f:[] for f in fields}
            for r in local:
                v,ok=values(r,issue(r),lag,model,records)
                if ok:cycle_rows.append(r)
                for f in fields:
                    if f in v:individual[f].append(r)
                if all(f in v for f in fields):paired.append({**r,"nwp":v})
            out["experiments"][model+"_"+str(lag)]={"cycle":period_counts(cycle_rows),
                "individual_fields":{f:counts(rs) for f,rs in individual.items()},
                "complete":evaluate(paired,models,fields)}
    return out

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","point","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    records,inv=archive(a.point)
    refs,rows,qc=collect(a.drive,a.release,load_hourly(a.drive,a.release,a.checkpoint))
    out={"schema":"wawp-phase5d1a-paired-gate-v1","status":"research_only_no_promotion","archive":inv,
         "observation_label_counts":qc,"results":run(refs,rows,records),
         "notes":["Only 2025-2026 minute inputs required; same existing QC parser and rainfall label reconciliation. Reference and frozen local models fit 2025 explicit-degree header only. No new NWP-integrated fit in this audit.",
                  "Fixed exact 00/12 cycle under 6/12h assumed delay, no fallback. Issue predictors and next-hour model precipitation. Actual dissemination not proved.",
                  "Complete cases identical within each model/lag; cohorts can differ between models. UKMO lacks BLH. Rank AUC and rainfall-amount AP are descriptive; raw amount is not probability. No causal or prospective claim.",
                  "Fixed early/late WITA split Sep 1, min 50 training events on 40 days and 20 test events on 15 days; if eligible, separate prespecified fit still required. No threshold tuning on 2026."]}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps({"schema":out["schema"],"archive":inv,"observation_label_counts":qc,
        "local":{k:v for k,v in out["results"].items() if k!="experiments"},
        "experiments":{k:{"cycle":v["cycle"]["all"],"individual_fields":v["individual_fields"],
            "complete":{**v["complete"],"support":{x:y for x,y in v["complete"]["support"].items() if x!="monthly"}}}
            for k,v in out["results"]["experiments"].items()}},allow_nan=False),flush=True)
if __name__=="__main__":main()
