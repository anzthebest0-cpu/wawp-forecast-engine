"""Phase 5D1c: season/clock-matched NWP precursor contrasts, not a model fit."""
from __future__ import annotations
import argparse, collections, datetime as dt, json
from pathlib import Path
import numpy as np
from sklearn.metrics import roc_auc_score
from scripts.audit_multiscale_archive import START, END
from scripts.research_meteorological_signatures import load_hourly, direction_ok
from scripts.research_climatological_anomalies import collect
from scripts.research_paired_nwp_gate import archive, values, issue, MODELS, MOIST, INST, RAIN
from scripts.research_matched_precursors import summarize, match_feature

FIELDS=MOIST+INST+("boundary_layer_height",RAIN)
def prepare(rows,hourly):
    out=[]
    for r in rows:
        t=issue(r)
        if not START<=t<=END or not direction_ok(r["era"]) or r["light"]:continue
        naive=t.replace(tzinfo=None)
        provenance=tuple(hourly[naive+dt.timedelta(hours=k)][1] for k in (-2,-1,0,1))
        out.append({**r,"month":r["day"][:7],"provenance":provenance,"t":t})
    return out

def audit(rows,records):
    result={}
    for model in MODELS:
        for lag in (6,12):
            cases=[]
            for r in rows:
                v,ok=values(r,r["t"],lag,model,records)
                if ok:cases.append({**r,"features":{(f,0):x for f,x in v.items()}})
            comparisons=[]
            for f in FIELDS:
                key=(f,0)
                valid=[r for r in cases if key in r["features"]]
                q=summarize(cases,key)
                q.pop("window_minutes")
                y=[r["y"] for r in valid];x=[r["features"][key] for r in valid]
                q["valid_issues"]=len(valid)
                q["unmatched_rank_auc"]=float(roc_auc_score(y,x)) if sum(y)>=10 and sum(y)<len(y) else None
                rec,ctrl,_,_=match_feature(cases,key)
                if q["status"]=="descriptive_only":
                    # Reweight controls exactly as in the matched estimate,
                    # but ignore pairing in this diagnostic AUC.
                    e=[r["value"] for r in rec]
                    cv=np.concatenate([g["values"] for g in ctrl.values()])
                    cw=np.concatenate([np.full(len(g["values"]),g["n_events"]/len(g["values"])) for g in ctrl.values()])
                    q["unpaired_rank_same_matched_sample"]=float(roc_auc_score([1]*len(e)+[0]*len(cv),np.r_[e,cv],sample_weight=np.r_[np.ones(len(e)),cw]))
                    q["leave_one_event_month_out"]={}
                    for month in sorted({r["month"] for r in rec}):
                        rest=[r for r in rec if r["month"]!=month]
                        if len({r["day"] for r in rest})>=10:
                            q["leave_one_event_month_out"][month]={"events":len(rest),"rank":float(np.mean([r["rank"] for r in rest]))}
                if f=="convective_inhibition":
                    q["reported_sign_counts"]={"negative":sum(v<0 for v in x),"zero":sum(v==0 for v in x),"positive":sum(v>0 for v in x)}
                comparisons.append(q)
            result[model+"_"+str(lag)]={"cycle_issues":len(cases),"cycle_events":sum(r["y"] for r in cases),"comparisons":comparisons}
    return result

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","point","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();records,inv=archive(a.point)
    hourly=load_hourly(a.drive,a.release,a.checkpoint)
    _,rows,qc=collect(a.drive,a.release,hourly)
    cohort=prepare(rows,hourly)
    result={"schema":"wawp-phase5d1c-nwp-matched-v1","status":"research_only_no_promotion","archive":inv,
            "cohort":{"issues":len(cohort),"events":sum(r["y"] for r in cohort),"zero_controls":sum(not r["y"] for r in cohort)},
            "experiments":audit(cohort,records),
            "notes":["2026 overlap only, local complete features and explicit-degree header as 5D1a, light rain excluded. Exact year-month, WITA issue hour, header and hourly rain source provenance; at least five distinct zero-rain control dates; feature-specific coverage.",
                     "Exact 00/12 cycle under 6/12h assumed lag; no fallback. NWP predictors at issue except forecast rain ending t+1. Not actual historical receipt.",
                     "Retrospective matched controls use future outcome labels only to define comparison groups; not a deployable climatological reference. Signed rank AUC compares event to matched zero-rain controls; raw rank AUC is unconditional. Weighted same-sample unpaired rank is diagnostic only.",
                     "At least 10 matched event days for point estimates; 20 event days and 8 month blocks for intervals. Leave-one-event-month-out only with >=10 remaining days. Exploratory multiple comparisons; no integrated fit or threshold, no cross-model CIN sign conversion, no causal claims."]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps({"schema":result["schema"],"archive":inv,"cohort":result["cohort"]}),flush=True)
    for k,v in result["experiments"].items():
        print(json.dumps({"experiment":k,"cycle_issues":v["cycle_issues"],"cycle_events":v["cycle_events"],"comparisons":[{x:y for x,y in q.items() if x not in ("event_distribution","matched_control_distribution")} for q in v["comparisons"]]},allow_nan=False),flush=True)
if __name__=="__main__":main()
