"""5R4B1a: deterministic hourly event/control manifest. Aggregate outputs only."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,json
from pathlib import Path
from scripts.audit_full_minute_archive import original_hourly,sha,checkpoint_rain
from scripts.reconcile_hourly_originals import reconcile
H=dt.timedelta(hours=1)
WITA=8*H
START=dt.datetime(2025,1,1)-WITA
END=dt.datetime(2026,11,23)-WITA
SEED="wawp-5r4b1a-20261211-v1" # preserve original deterministic ordering
TARGET=30
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def rank(t):
    return digest([SEED,t.isoformat()])
def local(t):return t+WITA
def group(t,era):
    l=local(t)
    return l.year,l.month,l.hour,era
def candidates(hourly):
    """Hourly rain at t labels (t-1h,t]; anchor t is preceding boundary."""
    events=co.defaultdict(list);controls=co.defaultdict(list);qc=co.Counter()
    for t in sorted(hourly):
        if not START+3*H<=t or t+2*H>=END:continue
        qc["anchors_examined"]+=1
        # Three complete dry hours ending at anchor; two known subsequent hours.
        records=[hourly.get(t+j*H) for j in (-2,-1,0,1,2)]
        if any(x is None or x[0] is None for x in records):
            qc["incomplete_window"]+=1;continue
        if len({x[1] for x in records})!=1:
            qc["provenance_or_header_transition"]+=1;continue
        if any(x[0]!=0 for x in records[:3]):continue
        qc["dry_antecedent_anchors"]+=1
        k=group(t,records[0][1])
        if records[3][0]>=1.5:
            events[k].append(t);qc["rain_event_anchors"]+=1;qc["rain_events_"+records[0][1].split(":")[0]]+=1
        elif records[3][0]==records[4][0]==0:
            controls[k].append(t);qc["dry_control_anchors"]+=1;qc["dry_controls_"+records[0][1].split(":")[0]]+=1
    return events,controls,qc
def match(events,controls,target=TARGET):
    # Deterministic round-robin across year/month; no reuse of local dates;
    # at least 24 hours between any chosen anchors, including across groups.
    strata=co.defaultdict(list)
    for k,evs in events.items():
        for t in evs:strata[k[:2]].append((t,k))
    for v in strata.values():v.sort(key=lambda x:rank(x[0]))
    used=[];used_dates=set();pairs=[];qc=co.Counter()
    def eligible(t):
        return local(t).date() not in used_dates and all(abs(t-s)>=24*H for s in used)
    for month in sorted(strata):
        qc["event_months"]+=1
    while len(pairs)<target:
        any_left=False
        for month in sorted(strata):
            q=strata[month]
            while q:
                any_left=True
                t,k=q.pop(0)
                if not eligible(t):
                    qc["event_excluded_spacing"]+=1;continue
                pool=[c for c in controls.get(k,[]) if eligible(c) and abs(c-t)>=24*H and local(c).date()!=local(t).date()]
                if not pool:
                    qc["event_without_available_control"]+=1;continue
                c=min(pool,key=lambda x:(abs(x-t),rank(x)))
                pairs.append(dict(event_utc=t.isoformat(),control_utc=c.isoformat(),year=k[0],month=k[1],local_hour=k[2],header=k[3],provenance=k[3].split(":")[0]))
                used.extend([t,c]);used_dates.update([local(t).date(),local(c).date()])
                break
            if len(pairs)>=target:break
        if not any_left:break
    return pairs,qc
def merge_sources(original,legacy,all_months):
    # Never fill missing or quarantined original months from the checkpoint.
    result={t:(v,"checkpoint_legacy") for t,v in legacy.items() if "202412"<=t.strftime("%Y%m")<="202611" and t.strftime("%Y%m") not in all_months}
    result.update(original)
    return result

def load(drive,release,checkpoint):
    months,reconciliation,all_months=reconcile(drive,release)
    hourly={};source=[]
    for month,path in sorted(months.items()):
        if not "202412"<=month<="202611":continue
        lines=path.read_text(encoding="utf-8-sig").splitlines()
        era=digest([x.split() for x in lines[:4]])
        for t,v in original_hourly(path).items():
            if t in hourly:raise ValueError("duplicate hourly timestamp")
            hourly[t]=(v,"original_hourly:"+era)
        source.append(dict(month=month,sha256=sha(path),header_sha256=era))
    legacy=checkpoint_rain(checkpoint) # pinned SHA and SQLite integrity checked by existing loader
    hourly=merge_sources(hourly,legacy,all_months)
    source.append(dict(kind="checkpoint_legacy",sha256=sha(checkpoint)))
    return hourly,source,reconciliation,sorted(all_months-set(months))
def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","private-manifest","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    hourly,source,recon,quarantine=load(a.drive,a.release,a.checkpoint)
    events,controls,qc=candidates(hourly);pairs,mqc=match(events,controls)
    manifest=dict(schema="wawp-phase5r4b1a-r1-private-v2",seed=SEED,source=source,pairs=pairs)
    # Exact times are private station-derived metadata. No dates in artifact/logs.
    a.private_manifest.parent.mkdir(parents=True,exist_ok=True)
    a.private_manifest.write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    a.private_manifest.chmod(0o600)
    by_year=co.Counter(str(x["year"]) for x in pairs)
    by_month=co.Counter(f"{x['year']}-{x['month']:02d}" for x in pairs)
    by_hour=co.Counter(str(x["local_hour"]) for x in pairs)
    out=dict(schema="wawp-phase5r4b1a-r1-manifest-gate-v2",status="hourly_manifest_frozen_pending_minute_qc" if len(pairs)==TARGET else "insufficient_pairs",target=TARGET,pairs=len(pairs),manifest_sha256=digest(manifest),source_manifest_sha256=digest(source),source_month_count=sum("month" in x for x in source),hourly_rows=len(hourly),hourly_rows_by_provenance=dict(co.Counter(e.split(":")[0] for v,e in hourly.values() if v is not None)),pairs_by_provenance=dict(co.Counter(x["provenance"] for x in pairs)),checkpoint_sha256=source[-1]["sha256"],qc=dict(qc),matching_qc=dict(mqc),pairs_by_year=dict(by_year),pairs_by_month=dict(by_month),pairs_by_local_hour=dict(by_hour),unique_local_days=2*len(pairs),quarantined_months=quarantine,source_month_sha256={x["month"]:x["sha256"] for x in source if "month" in x},notes=["Original monthly hourly preferred; pinned checkpoint only in months with no original source; legacy sensor header unknown until minute QC; fixed UTC anchor preceding hourly rain label >=1.5 mm. Not exact onset. Controls require two subsequent dry hours; retrospective diagnostic comparison, not predictive verification.","Three dry antecedent hourly intervals, same provenance and available hourly header, exact local year-month-hour match, no date reuse, 24h separation between all anchors. Deterministic round-robin month sampling; greedy not maximum cardinality.","Private manifest is deleted after job; regenerate from identical selected source hashes and verify manifest digest before targeted minute/remote retrieval. No replacements after external fields inspected. Mandatory minute QC must confirm every selected pair shares explicit compatible minute headers and all five hourly boundary labels; legacy values are not independently instrument verified. Station timing, external availability and prospective validation remain unverified."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print(json.dumps(out,allow_nan=False),flush=True)
    if len(pairs)!=TARGET:raise SystemExit(1)
if __name__=="__main__":main()
