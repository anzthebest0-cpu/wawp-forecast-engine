"""Phase 5D0: read-only inventory of existing point and regional forecast archives.
No AWOS inputs, forecast fitting, provider requests or persistent numerical copies.
"""
from __future__ import annotations
import argparse, collections, datetime as dt, hashlib, json, math, re, tempfile, zipfile
from pathlib import Path
from src.archive_single_runs import verify_bundle
from src.model_acquisition import FIELDS
from scripts.titan_numeric_r2 import R2Archive, key

UTC=dt.timezone.utc
START=dt.datetime(2026,4,2,tzinfo=UTC)
END=dt.datetime(2026,11,23,23,tzinfo=UTC)
TARGETS=("temperature_2m","dew_point_2m","relative_humidity_2m","pressure_msl",
         "precipitation","cloud_cover","cloud_cover_low","cloud_cover_mid","cloud_cover_high",
         "cape","convective_inhibition","lifted_index","boundary_layer_height",
         "wind_speed_10m","wind_direction_10m")
MODELS=("gfs","ifs-025","ifs-010","aifs-025","icon")
def hours(start,end):
    while start<=end:
        yield start;start+=dt.timedelta(hours=1)

def audit_point(folder):
    accepted={};conflicts=set();rejected=[];planned=set();status=collections.Counter();bundles=0
    for p in sorted(folder.glob("single-runs-*.zip")):
        try:m=verify_bundle(p)
        except Exception as e:
            rejected.append({"bundle":p.name,"error_type":type(e).__name__});continue
        bundles+=1
        with zipfile.ZipFile(p) as z:
            for r in m["records"]:
                k=(r["model"],r["initialization_utc"]);planned.add(k);status[r["status"]]+=1
                if r["status"]!="accepted":continue
                if k in conflicts:continue
                if k in accepted:
                    if accepted[k][0]["sha256"]!=r["sha256"]:
                        conflicts.add(k);del accepted[k]
                    continue
                accepted[k]=(r,json.loads(z.read(r["member"])))
    models={}
    for model in sorted({k[0] for k in planned}):
        rs={dt.datetime.fromisoformat(k[1]):v for k,v in accepted.items() if k[0]==model}
        in_period=[t for t in rs if START<=t<=END]
        counts={f:sum(r["nonnull_counts"].get(f,0)>0 and f not in r["unit_issues"] for r,h in rs.values()) for f in TARGETS}
        result={"planned_unique":sum(k[0]==model for k in planned),"accepted_unique":len(rs),
                "conflicting_unique":sum(k[0]==model for k in conflicts),
                "first_init":min(rs).isoformat() if rs else None,"last_init":max(rs).isoformat() if rs else None,
                "accepted_in_overlap_period":len(in_period),"runs_with_valid_field":counts,"issue_coverage":{}}
        # Select newest archived common 00/12 cycle meeting assumed lag, never
        # choose a different cycle conditional on future target or field availability.
        common={t:v for t,v in rs.items() if t.hour in (0,12)}
        for lag in (6,12):
            total=collections.Counter();by_month=collections.defaultdict(collections.Counter)
            for t in hours(START,END):
                mon=t.strftime("%Y-%m");c=by_month[mon];c["expected"]+=1
                cutoff=t-dt.timedelta(hours=lag)
                base=cutoff.replace(hour=12 if cutoff.hour>=12 else 0,minute=0,second=0,microsecond=0)
                if base not in common:
                    c["missing_expected_cycle"]+=1;continue
                r,h=common[base];lead=int((t-base).total_seconds()/3600);a=h["hourly"]
                c["cycle_available"]+=1
                for field in TARGETS:
                    vals=a.get(field,[]);idx=lead+int(field=="precipitation")
                    # Future-valid precipitation is a forecast, never observed outcome.
                    if field in r["unit_issues"] or h["hourly_units"].get(field)!=FIELDS[field][1]:continue
                    if idx<len(vals) and vals[idx] is not None:
                        v=vals[idx]
                        if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v):
                            if field in ("cape","precipitation","wind_speed_10m","boundary_layer_height") and v<0:continue
                            if field.startswith("cloud_cover") or field=="relative_humidity_2m":
                                if not 0<=v<=100:continue
                            c[field]+=1
            for c in by_month.values():total.update(c)
            result["issue_coverage"][str(lag)]={"total":dict(total),"monthly":{k:dict(v) for k,v in by_month.items()}}
        models[model]=result
    return {"bundle_files":len(list(folder.glob("single-runs-*.zip"))),"verified_bundles":bundles,
            "rejected_bundles":rejected,"unique_planned":len(planned),"unique_accepted":len(accepted),
            "conflicting_keys":len(conflicts),"record_status_counts_including_duplicates":dict(status),
            "models":models,"period":[START.isoformat(),END.isoformat()]}

def r2_metadata():
    # Only list and GET small generation/proof JSON. No numerical packs or writes.
    r2=R2Archive(cap=4_000_000_000);inv=r2.inventory();counts=collections.Counter();cycles=collections.defaultdict(set)
    ids=sorted(int(m[1]) for k in inv if (m:=re.fullmatch(r"spatial-numerical-v1/generation-([0-9]+)\.json",k)))
    proof_ids={int(m[1]) for k in inv if (m:=re.fullmatch(r"spatial-numerical-v1/verified-([0-9]+)\.json",k))}
    def get(name,folder):
        size=inv[key(name)]
        if not 0<size<=262144:raise ValueError("metadata size")
        p=folder/name
        result=r2.request("get-object","--key",key(name),str(p))
        if result["ContentLength"]!=size or p.stat().st_size!=size:raise ValueError("size mismatch")
        return json.loads(p.read_bytes()),hashlib.sha256(p.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        folder=Path(d)
        for run in ids:
            if run not in proof_ids:counts["no_restore_receipt"]+=1;continue
            try:
                g,sha=get(f"generation-{run}.json",folder);p,_=get(f"verified-{run}.json",folder)
                if (g["schema"]!="titan-r2-regional-v1" or p["schema"]!="titan-r2-restore-proof-v1"
                    or g["source_run"]!=run or p["source_run"]!=run or p["marker_sha256"]!=sha
                    or p["catalog_sha256"]!=g["catalog_sha256"] or set(g["models"])!=set(MODELS)
                    or g["native_leads"]!=81 or p["native_leads"]!=81 or p["models"]!=5):
                    raise ValueError("receipt mismatch")
                for model,ref in g["models"].items():
                    if inv.get(key(ref["name"]))!=ref["bytes"]:raise ValueError("pack missing or size mismatch")
                counts["metadata_and_receipt_consistent"]+=1
                for model,ref in g["models"].items():cycles[model].add(str(ref["cycle"]))
            except Exception:
                counts["invalid_or_unreadable_marker"]+=1
    return {"objects":len(inv),"bucket_bytes":sum(inv.values()),"generation_markers":len(ids),
            "restore_receipts":len(proof_ids),"orphan_receipts":len(proof_ids-set(ids)),
            "checks":dict(counts),"cycles":{m:sorted(v) for m,v in cycles.items()},
            "operations":r2.calls,"scope":"metadata and previous restore proof only; no numerical readback in this audit"}

def main():
    p=argparse.ArgumentParser();p.add_argument("--point",type=Path);p.add_argument("--out",type=Path,required=True);p.add_argument("--r2",action="store_true");a=p.parse_args()
    result={"schema":"wawp-phase5d0-archive-feasibility-v1","status":"research_only_no_promotion",
            "notes":["Issue coverage is hypothetical explicit-cycle availability under 6/12-hour assumed dissemination lag, not actual historical receipt. Missing expected cycle is not replaced by an older or future cycle.",
                     "Point predictors at issue hour, forecast precipitation at next valid hour. Coverage is theoretical clock coverage, not AWOS paired event support. No observations downloaded.",
                     "R2 metadata and restore proofs checked without downloading numerical arrays. Neither spatial diagnostic values nor historical satellite numerical coverage verified by this inventory."]}
    if a.point is not None:result["point"]=audit_point(a.point)
    if a.r2:result["r2"]=r2_metadata()
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="point"}),flush=True)
    if "point" in result:
        q=result["point"];print(json.dumps({k:v for k,v in q.items() if k!="models"}),flush=True)
        for m,v in q["models"].items():
            print(json.dumps({"model":m,**{k:x for k,x in v.items() if k!="issue_coverage"},"issue_coverage":{k:x["total"] for k,x in v["issue_coverage"].items()}}),flush=True)
if __name__=="__main__":main()
