"""Phase 5R2C: complete archive audit of candidate delayed-reset rainfall encoding."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math
from pathlib import Path
from scripts.audit_full_minute_archive import DAY,START,END,days,index,read_day,sha,checkpoint_rain,original_hourly
from scripts.reconcile_hourly_originals import reconcile
H=dt.timedelta(hours=1)

def ticks(v):
    if v is None or not math.isfinite(v) or v<0:return None
    n=round(v*10)
    return n if abs(v*10-n)<1e-6 else None

def inspect(values,expected,previous_expected):
    """61 samples: old :00 followed by :01...ending :00. Never clip negative changes."""
    if len(values)!=61:raise ValueError("61 samples required")
    a=[ticks(v) for v in values]
    c=co.Counter()
    c["timestamp_or_ra_gap"]=int(any(v is None for v in values))
    c["off_tenth_grid"]=int(any(v is not None and n is None for v,n in zip(values,a)))
    if any(v is None for v in a):return c,None
    c["complete_61"]=1
    end,prior=ticks(expected),ticks(previous_expected)
    if end is None:return c,None
    c["current_boundary_match"]=int(a[-1]==end)
    c["previous_boundary_available"]=int(prior is not None)
    c["previous_boundary_match"]=int(prior is not None and a[0]==prior)
    c["first_minute_drop"]=int(a[1]<a[0])
    c["previous_positive"]=int(a[0]>0)
    c["first_minute_drop_given_previous_positive"]=int(a[0]>0 and a[1]<a[0])
    increments=[a[1]]+[y-x for x,y in zip(a[1:-1],a[2:])]
    negative=sum(v<0 for v in increments)
    c["corrected_monotonic"]=int(negative==0)
    c["legacy_monotonic"]=int(all(x<=y for x,y in zip(a[:-2],a[1:-1])))
    c["negative_deltas"]=negative
    c["negative_delta_ticks"]=sum(-v for v in increments if v<0)
    c["end_boundary_drop"]=int(a[-1]<a[-2])
    # Telescoping equality is only a software invariant, not independent evidence.
    c["conservation_arithmetic"]=int(sum(increments)==a[-1])
    if negative or a[-1]!=end:return c,None
    c["candidate_current_valid"]=1
    if prior is None or a[0]!=prior:return c,None
    c["candidate_both_boundaries_valid"]=1
    return c,increments

def features(inc):
    if len(inc)!=60 or any(v<0 for v in inc):raise ValueError("invalid candidate increments")
    c=co.Counter(candidate_minutes=60,candidate_total_ticks=sum(inc),positive_minutes=sum(v>0 for v in inc))
    for n in (5,15,30):
        bins=[sum(inc[i:i+n]) for i in range(0,60,n)]
        c[f"candidate_{n}min_bins"]+=len(bins)
        c[f"positive_{n}min_bins"]+=sum(v>0 for v in bins)
        c[f"ge_1mm_{n}min_bins"]+=sum(v>=10 for v in bins)
        c[f"ge_5mm_{n}min_bins"]+=sum(v>=50 for v in bins)
    wet=[i for i,v in enumerate(inc) if v>0]
    if wet:
        c["first_positive_minute_bin_"+str(wet[0]//5+1)]+=1
        c["last_positive_minute_bin_"+str(wet[-1]//5+1)]+=1
    return c

def audit(drive,release,checkpoint):
    dm,rm=index(drive,DAY),index(release,DAY)
    months,recon,all_original=reconcile(drive,release)
    base=checkpoint_rain(checkpoint)
    hourly={t:(v,"checkpoint_legacy") for t,v in base.items() if t.strftime("%Y%m") not in all_original}
    for p in months.values():hourly.update({t:(v,"original_hourly") for t,v in original_hourly(p).items()})
    groups=co.defaultdict(co.Counter);coverage=co.defaultdict(co.Counter);qc=co.Counter()
    previous={};prev_era=None
    for day in days():
        key=day.strftime("%Y%m%d");p=dm.get(key) or rm.get(key);rows={};era=None
        if not p:qc["missing_days"]+=1
        elif key in dm and key in rm and sha(dm[key])!=sha(rm[key]):qc["conflicting_days"]+=1
        else:
            try:r,_,e,ok=read_day(p,day)
            except UnicodeError:r,e,ok={},None,False
            # Explicitly require recognized mm encoding; no inference for unknown headers.
            if ok and len(e.split("|")[-1].split(","))==11 and e.split("|")[-1].split(",")[9]=="mm":
                rows,era=r,e;qc["accepted_days"]+=1
            else:qc["rejected_days"]+=1
        start=dt.datetime.combine(day,dt.time())
        for h in range(24):
            t=start+h*H;v,src=hourly.get(t,(None,None))
            cov=coverage[str(day.year)+"|"+(src or "unavailable")]
            cov["expected_hours"]+=1
            if v is None:cov["hourly_label_missing"]+=1;continue
            wet="wet" if v>0 else "zero"
            cov["labelled_"+wet]+=1
            if era is None:cov["day_unavailable_"+wet]+=1;continue
            c=groups[era+"|"+str(day.year)+"|"+src+"|"+wet]
            c["labelled_hours"]+=1
            if h==0 and prev_era!=era:
                c["prior_day_missing_or_header_change"]+=1;continue
            def get(m):
                return (rows.get(m,{}) if m>=0 else previous.get(m+1440,{})).get("RA")
            a=[get(h*60+i) for i in range(-60,1)]
            prior,psrc=hourly.get(t-H,(None,None))
            if prior is not None and psrc!=src:c["mixed_hourly_provenance"]+=1
            stats,inc=inspect(a,v,prior);c.update(stats)
            if inc is not None:c.update(features(inc))
        previous,prev_era=rows,era
    return {"schema":"wawp-phase5r2c-minute-rain-validation-v1","status":"experimental_no_promotion",
            "period_utc":[str(START),str(END)],"qc":dict(qc),"hourly_reconciliation":recon,
            "quarantined_months":sorted(all_original-set(months)),"coverage":dict(coverage),"groups":dict(groups),
            "notes":["Candidate interval is :01 through ending :00; prior :00 used only for separate boundary/reset evidence.",
                     "First increment assumes zero reset before first minute. No clipping, interpolation or gap bridging; complete same-header 61-minute windows required.",
                     "Minute bins are conditional on both observed hourly boundaries matching and no negative internal increments; overlapping legacy and original provenance reported separately.",
                     "Hour conservation is telescoping arithmetic plus agreement with hourly export, not independent tipping-bucket verification. No exact physical onset or sensor accuracy certified.",
                     "No raw timestamps, minute series or models exported; documentation or independent gauge evidence remains necessary before operational use."]}

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();r=audit(a.drive,a.release,a.checkpoint)
    if r["qc"].get("accepted_days",0)<1900:raise ValueError("archive below expected support")
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="groups"},allow_nan=False),flush=True)
    for k,v in r["groups"].items():print(json.dumps({"group":k,"counts":v}),flush=True)
if __name__=="__main__":main()
