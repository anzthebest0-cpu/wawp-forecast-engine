"""R1 rainfall provenance and missingness: aggregate-only fixed-clock audit."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math
from pathlib import Path
from scripts.audit_full_minute_archive import DAY,index,read_day,sha,checkpoint_rain,original_hourly
from scripts.reconcile_hourly_originals import reconcile
from scripts.audit_minute_rain_reconstruction import ticks,inspect
from scripts.research_multiscale_minute_qc import accepted_era
H=dt.timedelta(hours=1);D=dt.timedelta(days=1)
START=dt.datetime(2025,1,1);END=dt.datetime(2026,11,23)
def compare(orig,legacy):
    c=co.Counter()
    for t,v in orig.items():
        if t not in legacy:c["original_timestamp_only"]+=1;continue
        c["overlap_timestamps"]+=1
        old=legacy[t]
        if v is None or old is None:
            c["both_missing" if v is None and old is None else "one_missing"]+=1;continue
        c["finite_compared"]+=1
        c["exact_numeric_matches"]+=int(v==old)
        c["within_0_05mm"]+=int(abs(v-old)<=.05)
        c["different_over_0_05mm"]+=int(abs(v-old)>.05)
        if v>0 or old>0:
            c["wet_union_compared"]+=1;c["wet_union_exact"]+=int(v==old)
        c["wet_dry_disagreement"]+=int((v>0)!=(old>0))
        c["threshold_1_5_disagreement"]+=int((v>=1.5)!=(old>=1.5))
    return dict(c)
def summarize(c):
    n=c.get("labelled_hours",0)
    return dict(c,any_unavailable_minute_fraction=(c.get("hours_with_unavailable_minutes",0)/n if n else None),unavailable_minute_fraction=(c.get("unavailable_minutes",0)/(60*n) if n else None))
def audit(drive,release,checkpoint):
    months,_,all_months=reconcile(drive,release);legacy=checkpoint_rain(checkpoint)
    orig={t:v for m,p in months.items() if "202412"<=m<="202611" for t,v in original_hourly(p).items()}
    overlap=compare(orig,legacy)
    hourly={t:(v,"checkpoint") for t,v in legacy.items() if t.strftime("%Y%m") not in all_months}
    hourly.update({t:(v,"original") for t,v in orig.items()})
    dm,rm=index(drive,DAY),index(release,DAY)
    day_qc=co.Counter();groups=co.defaultdict(co.Counter);reset=co.Counter();plateau=co.Counter()
    def read(day):
        k=day.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if p is None:day_qc["missing"]+=1;return {},None
        if k in dm and k in rm and sha(dm[k])!=sha(rm[k]):day_qc["conflict"]+=1;return {},None
        try:rows,_,era,ok=read_day(p,day)
        except UnicodeError:rows,era,ok={},None,False
        if not ok or not accepted_era(era):day_qc["unsupported"]+=1;return {},None
        day_qc["accepted"]+=1;return rows,era
    prev,pe=read(START.date()-D)
    day=START.date()
    while day<END.date():
        cur,ce=read(day);start=dt.datetime.combine(day,dt.time())
        for hh in range(24):
            t=start+hh*H;v,src=hourly.get(t,(None,None))
            if v is None:day_qc["hourly_label_missing"]+=1;continue
            # Ending boundary t: count expected minutes in (t-1h,t], excluding start.
            def row(m):return cur.get(m) if m>=0 else prev.get(m+1440)
            a=[row(hh*60+i) for i in range(-59,1)]
            gaps=sum(x is None for x in a);ra=sum(x is None or x.get("RA") is None for x in a)
            fields=sum(x is None or any(x.get(f) is None for f in ("T","Td","RH","QNH","WS")) for x in a)
            wet="dry" if v==0 else "trace_below_1_5" if v<1.5 else "wet_ge_1_5"
            for key in (src+"|"+wet,str(day.year)+"|"+src+"|"+wet):
                c=groups[key];c["labelled_hours"]+=1;c["unavailable_minutes"]+=gaps;c["hours_with_unavailable_minutes"]+=int(gaps>0)
                c["rain_missing_minutes"]+=ra;c["local_fields_missing_minutes"]+=fields
                c["hours_all_minutes_unavailable"]+=int(gaps==60)
                c["hours_partial_minute_gap"]+=int(0<gaps<60)
            prior,ps=hourly.get(t-H,(None,None))
            if prior is None or ps!=src or (hh==0 and pe!=ce) or ce is None:continue
            vals=[(row(hh*60+i) or {}).get("RA") for i in range(-60,1)]
            qc,inc=inspect(vals,v,prior)
            if prior>0:
                reset["prior_wet_labelled_hours"]+=1
                reset["complete_61"]+=qc.get("complete_61",0)
                reset["both_boundaries_valid"]+=qc.get("candidate_both_boundaries_valid",0)
                reset["first_minute_drop"]+=qc.get("first_minute_drop",0)
                if v>0:
                    reset["consecutive_wet_hours"]+=1;reset["consecutive_wet_both_boundaries_valid"]+=int(inc is not None)
            if inc is not None and v>0:
                plateau["valid_wet_hours"]+=1
                # Possible held-counter / burst pattern; not proof of telemetry stall.
                plateau["zero_run_ge20_then_jump_ge1mm"]+=int(any(inc[i]>=10 and all(z==0 for z in inc[i-20:i]) for i in range(20,60)))
        prev,pe=cur,ce;day+=D
    return dict(schema="wawp-phase5r4b2r1-rain-audit-v1",status="audit_completed_metadata_pending",period_utc=[START.isoformat(),END.isoformat()],overlap=overlap,quarantined_original_month_count=len(all_months-set(months)),availability={k:summarize(c) for k,c in sorted(groups.items())},day_qc=dict(day_qc),reset_checks=dict(reset),held_counter_screen=dict(plateau),notes=["Fixed clock hours with available labels; missing labels excluded, not assumed dry. Wet/dry availability associations are descriptive, not proof of MNAR; complete missing days and within-day gaps distinguished.","Original/checkpoint equality is numeric after parser scaling, not bit-level ETL validation. Zero overlap is inconclusive. Consecutive wet hours test reset more directly than dry-antecedent events, still not independent gauge validation.","Counter plateaus then jumps may represent real rain; no sensor diagnosis from this heuristic. No selected pair identities, raw observations, external case data or forecasting changes."])
def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();res=audit(a.drive,a.release,a.checkpoint)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(res,indent=2,allow_nan=False)+"\n")
    print(json.dumps(res,allow_nan=False),flush=True)
if __name__=="__main__":main()
