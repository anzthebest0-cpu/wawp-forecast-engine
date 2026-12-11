"""Phase 5R1. Aggregate observation-semantics diagnostics, no model fitting."""
from __future__ import annotations
import argparse, collections as co, datetime as dt, json, math
from pathlib import Path
from scripts.audit_full_minute_archive import START,END,DAY,HOUR,days,index,read_day,sha,original_hourly,checkpoint_rain

from scripts.reconcile_hourly_originals import reconcile

def tick(x):
    return int(round(x*10))

def rain_interval(series,t):
    """Competing hypotheses at a verified interval-ending hour, not labels."""
    rr=[series.get(t+dt.timedelta(minutes=i)) for i in range(-60,1)]
    if any(x is None for x in rr):return None
    a=[tick(x) for x in rr];end=a[-1]
    return {"boundary_t":end,"boundary_t_minus_1":a[-2],
            "sum_last_60":sum(a[1:]),"sum_previous_60":sum(a[:-1]),
            "max_last_60":max(a[1:]),"nondecreasing_within_hour":all(x<=y for x,y in zip(a[:-2],a[1:-1])),
            "boundary_drop":a[-1]<a[-2]}

def solar_summary(sums,counts):
    means=[s/n if n else None for s,n in zip(sums,counts)]
    if not all(n>=30 for n in counts):return {"status":"insufficient_hour_support","counts":counts}
    peak=max(range(24),key=lambda h:means[h])
    return {"status":"descriptive","counts":counts,"mean_by_file_clock_hour":means,
            "peak_file_hour":peak,"peak_if_utc_wita":(peak+8)%24,
            "mean_if_utc_night_hours":sum(means[h] for h in (12,13,14,15,16,17,18,19,20,21))/10,
            "mean_if_wita_night_hours":sum(means[h] for h in (20,21,22,23,0,1,2,3,4,5))/10}

def audit(drive,release,checkpoint):
    dm,rm=index(drive,DAY),index(release,DAY)
    months,reconciliation,all_original_months=reconcile(drive,release)
    base=checkpoint_rain(checkpoint)
    hourly={t:(v,"checkpoint_legacy") for t,v in base.items() if t.strftime("%Y%m") not in all_original_months}
    for k,p in months.items():
        hourly.update({t:(v,"original_hourly") for t,v in original_hourly(p).items()})
    group=co.defaultdict(co.Counter);solar=co.defaultdict(lambda:([0.]*24,[0]*24))
    qnh=co.defaultdict(co.Counter);wind=co.defaultdict(co.Counter)
    rain=co.defaultdict(co.Counter);availability=co.defaultdict(co.Counter)
    qc=co.Counter();previous={};prev_era=None
    for day in days():
        k=day.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if not p or (k in dm and k in rm and sha(dm[k])!=sha(rm[k])):
            qc["missing_or_conflicting_days"]+=1;previous={};prev_era=None;continue
        try:rows,_,era,ok=read_day(p,day)
        except UnicodeError:rows,era,ok={},"bad_encoding",False
        if not ok:
            qc["rejected_days"]+=1;previous={};prev_era=None;continue
        qc["accepted_days"]+=1
        key=era+"|"+str(day.year);c=group[key];c["days"]+=1;c["retained_minutes"]+=len(rows)
        c["missing_minutes"]+=1440-len(rows)
        start=dt.datetime.combine(day,dt.time())
        prev=previous if prev_era==era else {}
        series={start+dt.timedelta(minutes=m-1440):r.get("RA") for m,r in prev.items() if m>=1380}
        series.update({start+dt.timedelta(minutes=m):r.get("RA") for m,r in rows.items()})
        ss,nn=solar[key]
        for m,r in rows.items():
            if r.get("SOL") is not None:ss[m//60]+=r["SOL"];nn[m//60]+=1
            v=r.get("QNH");old=(rows.get(m-1,{}) if m else prev.get(1439,{}))
            if v is not None:
                qnh[key]["valid"]+=1;qnh[key]["tenths_digit_"+str(tick(v)%10)]+=1
                if old.get("QNH") is not None:
                    delta=tick(v)-tick(old["QNH"])
                    qnh[key]["adjacent_pairs"]+=1
                    if delta:qnh[key]["nonzero_changes"]+=1
                    qnh[key]["abs_delta_ticks_"+str(min(abs(delta),51))]+=1
            ws,wd=r.get("WS"),r.get("WD")
            wind[key]["both_valid"]+=int(ws is not None and wd is not None)
            if ws is not None:
                wind[key]["calm" if ws==0 else "noncalm"]+=1
                wind[key][("calm_" if ws==0 else "noncalm_")+("missing_direction" if wd is None else "zero_direction" if wd==0 else "360_direction" if wd==360 else "other_direction")]+=1
            if r.get("WGS") is not None:wind[key]["gust_valid"]+=1
            if m%60:
                a,b=old.get("RA"),r.get("RA")
                if a is not None and b is not None:
                    c["within_hour_adjacent_rain_pairs"]+=1
                    if b<a:c["within_hour_decreases"]+=1
                    if b>a:c["within_hour_increases"]+=1
                    if b>0:c["within_hour_positive_minutes"]+=1
        for h in range(24):
            t=start+dt.timedelta(hours=h);v,source=hourly.get(t,(None,None))
            if v is None:continue
            rr=rain[key+"|"+source];rr["hourly_available"]+=1
            wet=v>0;rr["wet_hourly"]+=int(wet)
            row=rows.get(h*60,{})
            state=availability[key+"|"+source+"|"+("wet" if wet else "zero")]
            state["hourly_labels"]+=1
            state["boundary_present"]+=int(bool(row))
            for f in ("RA","QNH","T","Td","RH","WS","WD","SOL"):
                state[f+"_available"]+=int(row.get(f) is not None)
            if row.get("RA") is not None:
                rr["boundary_pairs"]+=1;rr["boundary_matches"]+=int(abs(row["RA"]-v)<=.05)
                rr["wet_boundary_pairs"]+=int(wet);rr["wet_boundary_matches"]+=int(wet and abs(row["RA"]-v)<=.05)
            hyp=rain_interval(series,t)
            if hyp is None:continue
            rr["complete_61_minute_windows"]+=1
            # Dry windows would artificially inflate agreement: report wet separately.
            if wet:
                rr["wet_complete_windows"]+=1
                for f in ("boundary_t","boundary_t_minus_1","sum_last_60","sum_previous_60","max_last_60"):
                    rr["wet_match_"+f]+=int(hyp[f]==tick(v))
                rr["wet_nondecreasing_within_hour"]+=int(hyp["nondecreasing_within_hour"])
                rr["wet_boundary_drop"]+=int(hyp["boundary_drop"])
        previous,prev_era=rows,era
    return {"schema":"wawp-phase5r1-observation-semantics-v1","status":"research_only_no_promotion",
            "period":[str(START),str(END)],"hourly_reconciliation":reconciliation,"quarantined_hourly_months":sorted(all_original_months-set(months)),"qc":dict(qc),"groups":dict(group),
            "solar":{k:solar_summary(*v) for k,v in solar.items()},"qnh":dict(qnh),"wind":dict(wind),
            "rain_hypotheses":dict(rain),"missingness_by_observed_hour":dict(availability),
            "notes":["All groups are header and file-clock year; header identity is not instrument identity.",
            "Original hourly strict extensions accepted only after exact overlapping record and header agreement; unresolved months withheld with no checkpoint substitution.",
            "Minute rainfall hypothesis matching is descriptive, not proof of intermediate accumulation semantics. No subhourly rain increments reconstructed. Exact hour-end versus prior-minute and sum/max comparisons use only complete 61-minute windows, wet denominators separate.",
            "Solar hour profile tests timestamp plausibility, not certified timezone; local solar time differs from WITA. QNH digit and adjacent change histograms describe encoded granularity, not sensor accuracy. Abs delta bin 51 means >=5.1 hPa.",
            "Missingness conditional on available hourly labels and accepted minute days cannot establish missingness mechanism. Wind zero/360 encoding counts do not certify legacy units. No event reconstruction, fitting or production changes."]}

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();r=audit(a.drive,a.release,a.checkpoint)
    if r["qc"].get("accepted_days",0)<1900:raise ValueError("archive below expected support")
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"schema":r["schema"],"qc":r["qc"],"hourly_reconciliation":r["hourly_reconciliation"],"quarantined_hourly_months":r["quarantined_hourly_months"]}),flush=True)
    for k in r["groups"]:
        print(json.dumps({"group":k,"counts":r["groups"][k],"solar":r["solar"][k],"qnh":r["qnh"][k],"wind":r["wind"][k]},allow_nan=False),flush=True)
    for k,v in r["rain_hypotheses"].items():print(json.dumps({"rain_group":k,"counts":v}),flush=True)
    for k,v in r["missingness_by_observed_hour"].items():print(json.dumps({"availability_group":k,"counts":v}),flush=True)
if __name__=="__main__":main()
