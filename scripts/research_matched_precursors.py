"""Phase 5B: matched rainfall precursor contrasts, no operational predictions.

Exact hourly issue times; same label contract as 5A. Controls have ZERO
next-hour rain (light rain excluded). All matching is retrospective.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from scripts.research_meteorological_signatures import (
    CORE, WINDOWS, WITA, eligible_label, iter_observed_days, load_hourly,
    split, tendencies,
)

FIELDS=CORE+("WDabs",)
MIN_DAYS=10
MIN_CONTROLS=5
CI_DAYS=20
CI_MONTHS=8
N_BOOT=1000
SEED=20261211


def collect_issues(drive,release,hourly):
    """One parse of the minute files. Retain only ephemeral issue features."""
    issues=[]; boundaries={}; previous={}; previous_era=None
    for day,rows,era in iter_observed_days(drive,release):
        if not rows:
            previous={};previous_era=None;continue
        for minute in range(0,1440,60):
            current=rows.get(minute,{})
            if not current:continue
            t=dt.datetime.combine(day,dt.time())+dt.timedelta(minutes=minute)
            boundaries[t]=current.get("RA")
            features={}
            for w in WINDOWS:
                k=minute-w
                old=rows.get(k,{}) if k>=0 else previous.get(k+1440,{}) if previous_era==era else {}
                for f,v in tendencies(current,old,era).items():
                    if math.isfinite(v):features[(f,w)]=v
            issues.append((t,era,features))
        previous,previous_era=rows,era
    result=[]; counts=collections.Counter()
    for t,era,features in issues:
        label=eligible_label(t,hourly,boundaries)
        if label is None:continue
        y,rain=label;local=t+WITA;group=split(t)
        counts[group+"_eligible"]+=1
        if y: counts[group+"_events"]+=1
        elif rain>0:
            counts[group+"_light_excluded"]+=1;continue
        else:counts[group+"_zero_controls"]+=1
        provenance=tuple(hourly[t+dt.timedelta(hours=k)][1] for k in (-2,-1,0,1))
        result.append({"split":group,"month":local.strftime("%Y-%m"),"hour":local.hour,
                       "day":local.date().isoformat(),"era":era,"y":y,
                       "provenance":provenance,
                       "season":"Nov-Apr" if local.month in (11,12,1,2,3,4) else "May-Oct",
                       "features":features})
    return result,dict(counts)


def stratum(row):
    return (row["split"],row["month"],row["hour"],row["era"],row["provenance"])


def weighted_quantiles(values,weights):
    v=np.asarray(values,dtype=float);w=np.asarray(weights,dtype=float)
    order=np.argsort(v,kind="stable");v=v[order];w=w[order]
    # Weighted empirical inverse CDF; no interpolation across discrete levels.
    cum=np.cumsum(w);idx=np.searchsorted(cum,np.array([.05,.25,.5,.75,.95])*cum[-1],side="left")
    return dict(zip(("q05","q25","q50","q75","q95"),[float(x) for x in v[np.minimum(idx,len(v)-1)]]))


def match_feature(rows,feature):
    """Each eligible event gets all zero-rain controls in its exact stratum.

    Feature-specific valid endpoints, min five distinct control days.
    No future dry-day filter. Reuse is explicit; month blocks contain all
    case and control dependence within each matching stratum.
    """
    groups=collections.defaultdict(lambda:[[],[]])
    for r in rows:
        val=r["features"].get(feature)
        if val is not None and math.isfinite(val):groups[stratum(r)][r["y"]].append(r)
    records=[]; controls={}
    available_events=sum(r["y"] for r in rows)
    feature_events=sum(len(g[1]) for g in groups.values())
    for key,(dry,events) in sorted(groups.items()):
        if not events or len({r["day"] for r in dry})<MIN_CONTROLS:continue
        values=np.asarray([r["features"][feature] for r in dry],dtype=float)
        ref=float(np.median(values))
        controls[key]={"values":values,"days":{r["day"] for r in dry},"n_events":len(events)}
        for e in events:
            x=float(e["features"][feature])
            # Conditional rank discrimination, half credit for ties.
            rank=float(np.mean((x>values)+0.5*(x==values)))
            records.append({"day":e["day"],"month":e["month"],"value":x,
                            "diff":x-ref,"rank":rank,"n_controls":len(dry)})
    return records,controls,available_events,feature_events


def month_bootstrap(records):
    """Resample year-month blocks; all shared controls remain in their block.

    Conditional on available months; cannot remove between-month storm
    dependence or establish prospective skill. Point estimate weights events.
    """
    blocks=collections.defaultdict(list)
    for r in records:blocks[r["month"]].append(r)
    if len(blocks)<CI_MONTHS or len({r["day"] for r in records})<CI_DAYS:return None
    groups=list(blocks.values())
    diffs=[np.asarray([r["diff"] for r in g]) for g in groups]
    ranks=[np.asarray([r["rank"] for r in g]) for g in groups]
    rng=np.random.default_rng(SEED)
    draws=np.empty((N_BOOT,3))
    for i in range(N_BOOT):
        ids=rng.integers(0,len(groups),size=len(groups))
        d=np.concatenate([diffs[j] for j in ids]);a=np.concatenate([ranks[j] for j in ids])
        draws[i]=[np.mean(d),np.median(d),np.mean(a)]
    q=np.quantile(draws,[.025,.975],axis=0)
    return {k:[float(q[0,j]),float(q[1,j])] for j,k in enumerate(("mean_paired_difference","median_paired_difference","conditional_rank_auc"))}


def summarize(rows,feature):
    rec,ctrl,n_total,n_valid=match_feature(rows,feature)
    dates={r["day"] for r in rec};months={r["month"] for r in rec}
    out={"field":feature[0],"window_minutes":feature[1],
         "eligible_events":n_total,"valid_feature_events":n_valid,"matched_events":len(rec),
         "matched_event_days":len(dates),"matched_month_blocks":len(months),
         "unique_control_issues":sum(len(g["values"]) for g in ctrl.values()),
         "unique_control_days":len(set().union(*(g["days"] for g in ctrl.values()))) if ctrl else 0,
         "matched_strata":len(ctrl),"status":"insufficient_support"}
    if len(dates)<MIN_DAYS:return out
    event=np.array([r["value"] for r in rec])
    diff=np.array([r["diff"] for r in rec])
    cv=np.concatenate([g["values"] for g in ctrl.values()])
    # One unit total control weight for each event; if a stratum has k events,
    # distribute k equally among its control issues.
    cw=np.concatenate([np.full(len(g["values"]),g["n_events"]/len(g["values"])) for g in ctrl.values()])
    rank=float(np.mean([r["rank"] for r in rec]))
    out.update(status="descriptive_only",event_distribution=weighted_quantiles(event,np.ones(len(event))),
               matched_control_distribution=weighted_quantiles(cv,cw),
               mean_paired_difference=float(np.mean(diff)),median_paired_difference=float(np.median(diff)),
               fraction_event_above_control_median=float(np.mean(diff>0)),
               fraction_event_below_control_median=float(np.mean(diff<0)),
               conditional_rank_auc=rank,cliffs_delta=2*rank-1,
               month_block_95ci=month_bootstrap(rec))
    return out


def analyze(rows):
    result=[]
    for stage in ("development","selection","test"):
        stage_rows=[r for r in rows if r["split"]==stage]
        # Primary pooled summary respects exact within-era matching. Secondary
        # season and era views are descriptive, never a new decision threshold.
        scopes=[("all","all",stage_rows)]
        scopes += [("season",s,[r for r in stage_rows if r["season"]==s]) for s in ("Nov-Apr","May-Oct")]
        scopes += [("era",e,[r for r in stage_rows if r["era"]==e]) for e in sorted({r["era"] for r in stage_rows})]
        for scope,name,subset in scopes:
            for field in FIELDS:
                for w in WINDOWS:
                    result.append({"split":stage,"scope":scope,"group":name,**summarize(subset,(field,w))})
    return result


def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    hourly=load_hourly(a.drive,a.release,a.checkpoint)
    rows,counts=collect_issues(a.drive,a.release,hourly)
    results=analyze(rows)
    out={"schema":"wawp-phase5b-matched-precursors-v1","status":"research_only_no_promotion",
         "coverage":counts,"comparisons":results,
         "notes":["Fixed hourly issue t; next interval >=1.5 mm vs exactly zero rain; three previous dry hours and all four minute/hour boundaries reconciled.",
                  "Exact year-month, WITA hour, chronological partition, sensor header, and four-label source provenance matching. Minimum five valid distinct control dates.",
                  "Only observed features at or before t; no interpolation, cross-header endpoint, gust or thunderstorm inference. Light rain excluded, no future full-day dry requirement.",
                  "Separate feature-specific cohorts; WDabs only explicit-degree metadata with non-calm endpoints. Bearing reference remains unverified.",
                  "Conditional rank AUC = chance event tendency exceeds matched control, half credit ties; not unconditional forecast ROC-AUC or probability skill.",
                  "Control quantiles weighted equally per event; matched control reuse accounted for within month blocks. 1000 year-month block replicates; intervals withheld below 20 event days or 8 month blocks.",
                  "Many correlated comparisons; nominal unadjusted intervals are exploratory. No thresholds selected, no physical causality or independent prospective claims. 2026 previously inspected."]}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(out,allow_nan=False,separators=(",",":"))+"\n")
    print(json.dumps({"schema":out["schema"],"coverage":counts,
                      "comparison_count":len(results),
                      "supported_count":sum(r["status"]=="descriptive_only" for r in results)}),flush=True)
    # Aggregate summaries only, no raw rows, dates or event-level information.
    for r in results:
        if r["scope"]=="all" and r["status"]=="descriptive_only":
            print(json.dumps({k:r[k] for k in ("split","field","window_minutes","matched_events","matched_event_days","median_paired_difference","conditional_rank_auc","month_block_95ci")}),flush=True)

if __name__=="__main__":main()
