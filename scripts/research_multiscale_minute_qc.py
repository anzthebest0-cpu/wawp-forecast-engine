"""5R4B1b: frozen matched-pair minute QC, private working files only."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,statistics as st,math
from pathlib import Path
from scripts.research_multiscale_manifest import load,candidates,match,digest,SEED,H,WITA
from scripts.audit_full_minute_archive import DAY,index,read_day,sha
from scripts.audit_minute_rain_reconstruction import inspect,ticks
from scripts.research_local_mechanisms import mean_vector
M=dt.timedelta(minutes=1)
EXPECTED="1d686b41d303da83a1e44aacf5a0c14cb7069060eacef9f4effc1924a8a9e038"
EXPECTED_SOURCE="fb484fdfd2c2531b22dd0a4b3ac6c16cefcd38eaeaef44a443f88fae0466870d"
MIN_PAIRS=20
FIELDS=("QNH","T","Td","RH","WS")
def anchors(pair):
    return [dt.datetime.fromisoformat(pair[k]) for k in ("event_utc","control_utc")]
def required_days(pairs):
    days=set()
    for p in pairs:
        for t in anchors(p):
            a=(t-184*M).date();z=(t+120*M).date()
            while a<=z:days.add(a);a+=dt.timedelta(days=1)
    return sorted(days)
def frozen(drive,release,checkpoint):
    hourly,source,_,_=load(drive,release,checkpoint)
    events,controls,_=candidates(hourly);pairs,_=match(events,controls)
    manifest=dict(schema="wawp-phase5r4b1a-r1-private-v2",seed=SEED,source=source,pairs=pairs)
    if digest(source)!=EXPECTED_SOURCE or digest(manifest)!=EXPECTED or len(pairs)!=30:
        raise ValueError("frozen source or event manifest digest mismatch")
    return hourly,manifest
def accepted_era(era):
    u=era.split("|")[-1].split(",")
    return len(u)==11 and u[7]=="hPa" and u[9]=="mm" and "|kt,deg,kt,deg," in era
def reader(drive,release,days):
    dm,rm=index(drive,DAY),index(release,DAY);out={};counts=co.Counter();sources=[]
    for d in days:
        k=d.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if not p:out[d]=({},None,"missing_minute_day");counts["missing"]+=1;continue
        if k in dm and k in rm and sha(dm[k])!=sha(rm[k]):
            out[d]=({},None,"conflicting_minute_copies");counts["conflicting"]+=1;continue
        try:rr,_,era,ok=read_day(p,d)
        except UnicodeError:rr,era,ok={},None,False
        if not ok or not accepted_era(era):
            out[d]=({},None,"unsupported_minute_header");counts["unsupported_header"]+=1;continue
        out[d]=(rr,era,None);counts["accepted"]+=1
        sources.append([k,sha(p),digest(era)])
    return out,dict(counts),sources
def case(t,role,provenance,hourly,days):
    errors=set();records={};eras=set()
    for m in range(-184,121):
        when=t+m*M;rows,era,why=days.get(when.date(),({},None,"missing_minute_day"))
        if why:errors.add(why);continue
        eras.add(era)
        r=rows.get(when.hour*60+when.minute)
        if r is None:errors.add("minute_timestamp_gap")
        else:records[m]=r
    if len(eras)!=1:errors.add("minute_header_transition_or_unavailable")
    if errors:return dict(errors=sorted(errors))
    def get(m,f):return records.get(m,{}).get(f)
    hr=[hourly.get(t+j*H,(None,None)) for j in range(-3,3)]
    if any(v is None for v,s in hr):errors.add("missing_sixth_or_other_hourly_boundary")
    if len({s for v,s in hr})!=1 or any(not s or s.split(":")[0]!=provenance for v,s in hr):
        errors.add("hourly_provenance_transition")
    if errors:return dict(errors=sorted(errors))
    vals=[v for v,s in hr]
    if any(ticks(get(j*60,"RA"))!=ticks(v) or ticks(v) is None for j,v in zip(range(-3,3),vals)):
        errors.add("hourly_minute_boundary_mismatch")
    bins=[]
    for j in range(-3,2):
        _,inc=inspect([get(j*60+k,"RA") for k in range(61)],vals[j+4],vals[j+3])
        if inc is None:errors.add("strict_rain_reconstruction_failure")
        else:bins.append(inc)
    if errors:return dict(errors=sorted(errors))
    if any(sum(x)!=0 for x in bins[:3]):errors.add("nonzero_dry_antecedent")
    if role=="event":
        if sum(bins[3])<15:errors.add("event_threshold_mismatch")
        onset=next((15*j for j in range(4) if sum(bins[3][15*j:15*(j+1)])>0),None)
        if onset is None:errors.add("onset_unavailable")
    else:
        onset=None
        if any(sum(x)!=0 for x in bins[3:]):errors.add("control_not_dry")
    # Complete field coverage at every planned endpoint, plus >=95% across
    # full window; wind vectors use trailing five samples, never future values.
    coverage={f:sum(get(m,f) is not None for m in range(-180,121))/301 for f in FIELDS}
    coverage["wind_vector"]=sum(mean_vector(get,m,1) is not None for m in range(-180,121))/301
    if any(v<.95 for v in coverage.values()):errors.add("local_field_coverage_below_95pct")
    endpoints=range(-120,121,15)
    if any(get(m,f) is None for m in endpoints for f in FIELDS):errors.add("local_endpoint_missing")
    if any(mean_vector(get,m,5) is None for m in endpoints):errors.add("five_minute_wind_endpoint_missing")
    if errors:return dict(errors=sorted(errors))
    return dict(errors=[],era=next(iter(eras)),onset=onset,coverage=coverage)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--stage",choices=("plan","validate"),required=True)
    for k in ("drive","release","checkpoint","private-dir","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.private_dir.mkdir(parents=True,exist_ok=True)
    hourly,manifest=frozen(a.drive,a.release,a.checkpoint)
    pairs=manifest["pairs"];wanted=required_days(pairs)
    if a.stage=="plan":
        names=["000OneMinute."+d.strftime("%Y%m%d")+".dat" for d in wanted]
        (a.private_dir/"needed.txt").write_text("\n".join(names)+"\n")
        print(json.dumps(dict(manifest_verified=True,pairs=len(pairs),required_utc_days=len(wanted))),flush=True)
        return
    days,day_qc,sources=reader(a.drive,a.release,wanted)
    eligible=[];fail=co.Counter();member=co.Counter();by_provenance=co.defaultdict(co.Counter);by_month=co.defaultdict(co.Counter);onsets=co.Counter();cov=co.defaultdict(list)
    for pair in pairs:
        t,c=anchors(pair);src=pair["provenance"];month=f"{pair['year']}-{pair['month']:02d}"
        by_provenance[src]["selected"]+=1;by_month[month]["selected"]+=1
        e=case(t,"event",src,hourly,days);d=case(c,"control",src,hourly,days)
        for role,x in (("event",e),("control",d)):
            for why in x["errors"]:member[role+"|"+why]+=1
        reasons=set(e["errors"]+d["errors"])
        if not reasons and e["era"]!=d["era"]:reasons.add("pair_minute_header_mismatch")
        if reasons:
            fail.update(reasons);by_provenance[src]["excluded"]+=1;by_month[month]["excluded"]+=1;continue
        eligible.append(dict(pair=pair,minute_header_sha256=digest(e["era"]),candidate_onset_offset_min=e["onset"]))
        by_provenance[src]["eligible"]+=1;by_month[month]["eligible"]+=1
        onsets[str(e["onset"])]+=1
        for role,x in (("event",e),("control",d)):
            for f,v in x["coverage"].items():cov[role+"|"+f].append(v)
    private=dict(schema="wawp-phase5r4b1b-private-v1",original_manifest_sha256=EXPECTED,minute_sources=sources,eligible=eligible)
    (a.private_dir/"eligible.json").write_text(json.dumps(private,sort_keys=True,indent=2)+"\n")
    (a.private_dir/"eligible.json").chmod(0o600)
    out=dict(schema="wawp-phase5r4b1b-qc-v1",status="eligible_manifest_frozen" if len(eligible)>=MIN_PAIRS else "insufficient_qc_pairs",original_manifest_sha256=EXPECTED,source_manifest_sha256=EXPECTED_SOURCE,eligible_manifest_sha256=digest(private),minute_sources_sha256=digest(sources),selected_pairs=len(pairs),eligible_pairs=len(eligible),excluded_pairs=len(pairs)-len(eligible),minimum_pairs=MIN_PAIRS,required_utc_days=len(wanted),minute_day_qc=day_qc,pair_exclusion_reasons=dict(fail),member_exclusion_reasons=dict(member),by_provenance=dict(by_provenance),by_month=dict(by_month),candidate_onset_offset_minutes=dict(onsets),eligible_field_coverage={k:dict(min=min(v),median=st.median(v)) for k,v in cov.items()},notes=["Six hourly boundary labels -3 to +2 required, five complete 61-sample intervals; no imputation. Candidate first positive 15-minute bin is not independently verified physical onset. Controls aligned to the event offset in later analysis.","Minute timestamps -184 through +120; exact common explicit-degree header within and between pair members; >=95% field coverage and complete planned endpoints. Exclusion reasons can overlap.","Frozen event manifest unchanged, no replacements. No remote atmospheric data retrieval. 20 pairs is a technical pilot gate, not statistical power certification. Exact-clock matched raw QNH differences cancel a common deterministic tide; no new tide fit here."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n");print(json.dumps(out,allow_nan=False),flush=True)
    if len(eligible)<MIN_PAIRS:raise SystemExit(1)
if __name__=="__main__":main()
