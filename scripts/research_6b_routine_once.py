"""One explicitly requested routine historical execution; not a general authorization bypass."""
from __future__ import annotations
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
from scripts import research_historical_robustness as h
REQUEST=Path("audit/local_weather_signatures/PHASE6B_ROUTINE_REQUEST_20261212.json")
EXPECTED={"schema":"wawp-phase6b-routine-request-v1","scope":"historical_6b_only","protocol_sha256":"b715ee8ea5a94edec5243d3fa045a1ce9d81fa7cf757730f8a49d27f8e326344","parent_sha":"d3e0efe9e40685fffc06485b76b5a99a2c12633d","commit_message":"Execute one routine historical Phase 6B archive experiment","execution":"one_commit_push_only","basis":"user_confirmed_existing_permission_applies_to_routine_historical_research","institutional_authority_independently_verified":False,"release":"restricted_aggregate_statistics_only","no_new_raw_publication":True,"no_durable_pair_storage":True,"no_locked_atmospheric_access":True,"no_production_changes":True}
WF="WAWP Phase 6B One-Time Routine Historical Experiment"
def validate_request(value,env,sha,parent,head,message,added):
    if value!=EXPECTED or sha!=EXPECTED["protocol_sha256"]:raise ValueError("request/protocol drift")
    fixed={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":h.EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+h.EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":WF}
    if any(env.get(k)!=v for k,v in fixed.items()):raise ValueError("one-time push gate")
    if head!=env.get("GITHUB_SHA") or parent!=EXPECTED["parent_sha"] or message!=EXPECTED["commit_message"] or not added:raise ValueError("one-time commit gate")
def gate():
    def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
    head=git("rev-parse","HEAD");parent=git("rev-parse","HEAD^")
    added=git("diff","--diff-filter=A","--name-only",parent,head,"--",str(REQUEST))==str(REQUEST)
    sha=h.protocol()
    validate_request(json.loads(REQUEST.read_text()),os.environ,sha,parent,head,git("log","-1","--format=%B"),added)
    return sha
def run(a,sha):
    daily,issues,bins,qc,hourly=h.collect_shared(a.drive,a.release,a.checkpoint)
    if qc["accepted_days"]<600:raise ValueError("insufficient archive support")
    data={str(j):h.assemble(daily,issues,bins,j)[0] for j in h.HORIZONS}
    data["direct_hourly_60"]=h.direct_hourly(daily,issues,hourly)
    result=h.parallel(data)
    report=dict(schema="wawp-phase6b-exploratory-v1",status="retrospective_no_promotion",protocol_sha256=sha,workers=4,archive_collections=1,accepted_days=qc["accepted_days"],results=result,new_atmospheric_bytes=0,locked_atmospheric_pairs_accessed=0,execution_scope="one_time_routine_historical",notes=["2026 previously inspected; no independent skill or causal inference. Same common feature cohort; direct hourly label not independent gauge. No-rain models still condition on complete past rain availability. Wind post-only training gate may be underpowered; no forced fit. Nominal intervals exploratory. No models or raw data exported. Existing scope confirmed by user; institutional authority not independently verified."])
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open("x") as f:json.dump(report,f,indent=2,allow_nan=False);f.write("\n")
def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=("gate","execute"),required=True)
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path)
    a=p.parse_args()
    try:
        sha=gate()
        if a.mode=="gate":print("One-time routine historical request and pinned protocol verified.");return
        run(a,sha);print("Restricted historical aggregates prepared.")
    except Exception:
        print("Routine experiment blocked or failed; private details withheld.",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
