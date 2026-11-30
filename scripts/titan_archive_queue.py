"""Bounded, read-only discovery for the private numerical archive queue."""
from datetime import datetime, timezone, timedelta

WORKFLOW=".github/workflows/titan_rolling_refresh.yml"
MODELS=("gfs","ifs-025","ifs-010","aifs-025","icon")
REQUIRED=("titan-rolling-baseline","titan-auto-publication-report",*("titan-full-cache-"+m for m in MODELS))
def stamp(s):
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Artifact expiry has no timezone")
    return d.astimezone(timezone.utc)

def plan(api, artifacts, valid_source, inventory, seeds, now=None):
    now=now or datetime.now(timezone.utc)
    # Scan the source workflow only, over the configured 30-day source retention
    # plus a one-day boundary allowance. Explicit historical seeds remain included.
    since=(now-timedelta(days=31)).strftime("%Y-%m-%dT%H:%M:%SZ")
    base="actions/workflows/titan_rolling_refresh.yml/runs?branch=main&status=success&per_page=100&created=%3E%3D"+since
    candidates=set(seeds)
    seen=set()
    for page in range(1,11):
        data=api(base+"&page="+str(page))
        runs=data["workflow_runs"]
        for r in runs:
            if r["id"] in seen: raise ValueError("Unstable source workflow pagination")
            seen.add(r["id"])
            if valid_source(r,r["id"]): candidates.add(r["id"])
        if len(seen)>=data["total_count"]: break
        if not runs: raise ValueError("Incomplete source workflow pagination")
    else: raise ValueError("Source workflow scan limit exceeded")
    ready=[];gaps=[];unknown=[];committed=0
    for run in sorted(candidates):
        if "generation-"+str(run)+".json" in inventory:
            committed+=1
            continue
        a=artifacts(run)
        # No baseline may mean a legitimate no-change run OR deleted artifacts.
        if "titan-rolling-baseline" not in a:
            unknown.append(run)
            continue
        missing=[n for n in REQUIRED if n not in a]
        if missing:
            gaps.append({"run":run,"reason":"missing_source_artifact","artifacts":missing})
            continue
        expired=[n for n in REQUIRED if a[n]["expired"] or stamp(a[n]["expires_at"])<=now or a[n]["size_in_bytes"]<=0]
        if expired:
            gaps.append({"run":run,"reason":"expired_or_empty_source","artifacts":expired})
            continue
        expiry=min(stamp(a[n]["expires_at"]) for n in REQUIRED)
        ready.append({"run":run,"expires_at":expiry.isoformat()})
    ready.sort(key=lambda x:(x["expires_at"],x["run"]))
    return {"scan_days":31,"candidates":len(candidates),"committed_marker_present":committed,"recoverable":ready,"source_gaps":gaps,"no_baseline_or_deleted":unknown}
