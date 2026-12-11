"""5R2: hourly episode support and targeted minute-encoding tests. No fitted models."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,statistics
from pathlib import Path
from scripts.audit_full_minute_archive import DAY,END,index,read_day,sha,original_hourly,checkpoint_rain
from scripts.reconcile_hourly_originals import reconcile
H=dt.timedelta(hours=1);M=dt.timedelta(minutes=1);WITA=dt.timedelta(hours=8)
START=dt.datetime(2021,7,19,4)
STOP=dt.datetime.combine(END,dt.time(23))
THRESHOLDS=(0.5,1.5,5.0)

def load(drive,release,checkpoint):
    months,reports,all_original=reconcile(drive,release)
    base=checkpoint_rain(checkpoint)
    rows={t:(v,"checkpoint_legacy") for t,v in base.items() if t.strftime("%Y%m") not in all_original}
    for p in months.values():rows.update({t:(v,"original_hourly") for t,v in original_hourly(p).items()})
    return {t:r for t,r in rows.items() if START<=t<=STOP},reports,sorted(all_original-set(months))

def value(rows,t):
    return rows.get(t,(None,None))[0]

def episodes(rows,start,stop):
    """Consecutive positive hourly intervals, not independent storm systems."""
    out=[];run=[]
    t=start
    while t<=stop+H:
        v=value(rows,t) if t<=stop else None
        if v is not None and v>0:
            run.append((t,v))
        elif run:
            first,last=run[0][0],run[-1][0]
            left=value(rows,first-H) if first>start else None
            right=value(rows,last+H) if last<stop else None
            out.append({"year":(first-H+WITA).year,"duration":len(run),"total":sum(v for _,v in run),
                        "peak":max(v for _,v in run),"left_censored":left is None,"right_censored":right is None,
                        "mixed_sources":len({rows[k][1] for k,_ in run})>1})
            run=[]
        t+=H
    return out

def summarize(rows,start=START,stop=STOP):
    annual=co.defaultdict(co.Counter);monthly=co.defaultdict(co.Counter);targets=co.defaultdict(co.Counter)
    t=start
    while t<=stop:
        v=value(rows,t);src=rows.get(t,(None,"missing"))[1] or "missing"
        # Label interval by ending local hour, not by issue time.
        loc=t+WITA
        counters=(annual[str(loc.year)],monthly[loc.strftime("%Y-%m")])
        for c in counters:
            c["expected_hours"]+=1
            if v is None:c["missing_or_invalid"]+=1;continue
            c["valid_hours"]+=1;c["source_"+src]+=1;c["wet_hours"]+=int(v>0)
            for q in THRESHOLDS:c[f"ge_{q:g}mm"]+=int(v>=q)
        # Targets use t as issue time and exact observed future interval endpoints.
        prev=[value(rows,t-i*H) if t-i*H>=start else None for i in range(3)]
        for horizon in (1,2,3):
            if t+horizon*H>stop:continue
            future=[value(rows,t+i*H) for i in range(1,horizon+1)]
            if v is None or any(x is None for x in future):continue
            sources={rows[t+i*H][1] for i in range(horizon+1)}
            source=next(iter(sources)) if len(sources)==1 else "mixed_sources"
            c=targets[f"{loc.year}|{horizon}h|{source}"]
            c["eligible"]+=1
            c["current_wet" if v>0 else "current_dry"]+=1
            c["any_future_wet"]+=int(any(x>0 for x in future))
            for q in THRESHOLDS:c[f"future_total_ge_{q:g}mm"]+=int(sum(future)>=q)
            c["dry_to_any_wet"]+=int(v==0 and any(x>0 for x in future))
            c["wet_to_all_wet"]+=int(v>0 and all(x>0 for x in future))
            c["wet_to_all_dry"]+=int(v>0 and all(x==0 for x in future))
            if horizon==1:
                c["wet_intensification_ge_1.5mm"]+=int(v>0 and future[0]-v>=1.5-1e-9)
                if all(x is not None for x in prev):
                    c["three_past_hours_available"]+=1
                    c["legacy_three_dry_eligible"]+=int(all(x==0 for x in prev))
                    c["legacy_three_dry_event"]+=int(all(x==0 for x in prev) and future[0]>=1.5)
                    c["one_dry_onset_ge_1.5mm"]+=int(v==0 and future[0]>=1.5)
                    c["redevelopment_after_one_dry"]+=int(v==0 and prev[1]>0 and future[0]>0)
                    c["redevelopment_after_two_dry"]+=int(v==0 and prev[1]==0 and prev[2]>0 and future[0]>0)
        t+=H
    ep=episodes(rows,start,stop);groups=co.defaultdict(list)
    for e in ep:groups[str(e["year"])].append(e)
    es={}
    for year,rr in [("all",ep),*sorted(groups.items())]:
        full=[e for e in rr if not e["left_censored"] and not e["right_censored"]]
        es[year]={"observed_runs":len(rr),"complete_runs":len(full),
                  "left_censored":sum(e["left_censored"] for e in rr),"right_censored":sum(e["right_censored"] for e in rr),
                  "mixed_sources":sum(e["mixed_sources"] for e in rr),
                  "complete_duration_hours":dict(co.Counter(str(e["duration"]) for e in full)),
                  "complete_median_duration_h":statistics.median(e["duration"] for e in full) if full else None,
                  "complete_peak_ge_5mm":sum(e["peak"]>=5 for e in full)}
    return {"annual":dict(annual),"monthly":dict(monthly),"target_support":dict(targets),"episodes":es}

def file_days(t):
    return {(t-H).date(),t.date(),(t+M).date()}

def choose_cases(rows,available):
    """One per year per predeclared transition; strongest wet after dry separately."""
    bins=co.defaultdict(list)
    for t,(v,src) in sorted(rows.items()):
        p=value(rows,t-H)
        if v is None or p is None or not file_days(t)<=available:continue
        y=(t+WITA).year
        if v>0 and p==0:bins[(y,"dry_to_wet")].append((t,v));bins[(y,"strong_dry_to_wet")].append((t,v))
        if v>0 and p>0:bins[(y,"wet_to_wet")].append((t,v))
        if v==0 and p>0:bins[(y,"wet_to_dry")].append((t,p))
    selected=[]
    for (y,kind),rr in sorted(bins.items()):
        rr.sort(key=lambda x:(x[1],x[0]))
        t,_=rr[-1] if kind=="strong_dry_to_wet" else rr[len(rr)//2]
        selected.append({"year":y,"kind":kind,"t":t.isoformat()})
    return selected

def inspect_window(a):
    # a[0]=previous hour endpoint; a[1:61] is the next hour; a[61] is next minute.
    if len(a)!=62 or any(v is None for v in a):return None
    a=[round(v*10) for v in a]
    return {"old_boundary_to_first_minute_drop":int(a[1]<a[0]),
            "ending_interval_nondecreasing":int(all(x<=y for x,y in zip(a[1:60],a[2:61]))),
            "legacy_window_nondecreasing":int(all(x<=y for x,y in zip(a[:59],a[1:60]))),
            "ending_boundary_drop":int(a[60]<a[59]),
            "following_minute_drop":int(a[61]<a[60]),
            "positive_end":int(a[60]>0),
            "inside_ending_interval_decreases":sum(x>y for x,y in zip(a[1:60],a[2:61]))}

def sample_audit(drive,release,plan,rows):
    dm,rm=index(drive,DAY),index(release,DAY);cache={};out=co.defaultdict(co.Counter)
    def get(t):
        day=t.date();key=day.strftime("%Y%m%d")
        if key not in cache:
            p=dm.get(key) or rm.get(key)
            if not p or (key in dm and key in rm and sha(dm[key])!=sha(rm[key])):cache[key]=({},None)
            else:
                try:r,_,era,ok=read_day(p,day)
                except UnicodeError:r,era,ok={},None,False
                cache[key]=(r,era) if ok else ({},None)
        r,era=cache[key];return r.get(t.hour*60+t.minute,{}).get("RA"),era
    for x in plan:
        t=dt.datetime.fromisoformat(x["t"]);c=out[x["kind"]];c["selected"]+=1
        window=[get(t+i*M) for i in range(-60,2)]
        if len({e for _,e in window})!=1 or window[0][1] is None:c["missing_or_header_transition"]+=1;continue
        a=[v for v,_ in window];r=inspect_window(a)
        if r is None:c["incomplete"]+=1;continue
        c["complete"]+=1
        if abs(a[0]-value(rows,t-H))>.05 or abs(a[60]-value(rows,t))>.05:
            c["boundary_disagreement"]+=1;continue
        c["both_boundaries_agree"]+=1;c.update(r)
    return dict(out)

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--inventory",type=Path);p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--stage",choices=["plan","sample"],required=True)
    a=p.parse_args();rows,reconciliation,quarantine=load(a.drive,a.release,a.checkpoint)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    if a.stage=="plan":
        available={dt.datetime.strptime(k,"%Y%m%d").date() for k in json.loads(a.inventory.read_text())}
        plan=choose_cases(rows,available)
        a.plan.write_text(json.dumps(plan))
        names=sorted({"000OneMinute."+d.strftime("%Y%m%d")+".dat" for x in plan for d in file_days(dt.datetime.fromisoformat(x["t"]))})
        if len(names)>48:raise ValueError("sample transfer cap")
        (a.plan.parent/"sample-files.txt").write_text("\n".join(names)+"\n")
        r={"schema":"wawp-phase5r2a-hourly-support-v1","reconciliation":reconciliation,"quarantine":quarantine,
           "period_utc":[START.isoformat(),STOP.isoformat()],"counts":summarize(rows),"sample_cases":len(plan),"sample_files":len(names),
           "notes":["Hourly-only descriptive target support. Adjacent positive hours define wet runs, not independent convective systems.",
                    "Missing hours censor runs; no imputation. Targets use prior state and exact future labels. All historic results exploratory; no fitting.",
                    "Thresholds 0.5/1.5/5 mm are research sensitivities, not aviation criteria. Source-specific and mixed-source counts separate.",
                    "No minute-boundary confirmation for every label in this phase; original and legacy provenance retained."] }
    else:
        plan=json.loads(a.plan.read_text())
        r={"schema":"wawp-phase5r2b-minute-encoding-v1","sample":sample_audit(a.drive,a.release,plan,rows),
           "notes":["Targeted nonrandom sample; no raw sequences or dates published. Same-header complete 62-minute windows and both hourly boundaries must agree.",
                    "Compare hour-ending :01 through :00 monotonicity with prior :00 through :59 convention; examine reset immediately after boundary.",
                    "This can support or reject export hypotheses but cannot certify subhourly amounts or exact onset without independent instrument documentation."]}
    a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps(r,allow_nan=False),flush=True)
if __name__=="__main__":main()
