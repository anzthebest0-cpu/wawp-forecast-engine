"""Shared scope adapter; preserves both original experiment gates and pinned protocols.
Does not grant institutional permission or create an approval. No private I/O.
"""
import argparse,datetime as dt,hashlib,json,os,sys
from pathlib import Path
PIN=Path("audit/local_weather_signatures/RESEARCH_SHARED_SCOPE.json")
EXPECTED={"schema":"wawp-shared-research-scope-v1","repository":"anzthebest0-cpu/wawp-forecast-engine","branch":"codex/local-weather-signature-research","approved_existing_scope":["historical_6b","multiscale_p6"],"historical_protocol_sha256":"b715ee8ea5a94edec5243d3fa045a1ce9d81fa7cf757730f8a49d27f8e326344","multiscale_amendment_sha256":"12b26ca8635c4da91afffd9dcd06a261a3f9b1eaafb6ca0af70c18cdcb3b7513","pilot_sha256":"36ec8c92cd90b2d3bfbaceeb1fbdc37b9e9727c587682eee700ada34fb57555b","environment":"wawp-research","secret":"WAWP_RESEARCH_SCOPE","status":"candidate_existing_authorization_reference_required"}
FIELDS={"schema","approved_by","authorization_reference","expires_utc","temporary_ci_processing_approved","public_aggregate_release_approved","public_archive_requests_approved","no_production_changes","no_locked_atmospheric_access","scope"}
SCOPES={"historical_6b","multiscale_p6"}
def validate_manifest():
    x=json.loads(PIN.read_text())
    if x!=EXPECTED:raise ValueError("shared scope manifest drift")
    for path,key in (("PHASE6B_PROTOCOL.json","historical_protocol_sha256"),("PHASE5R4B2R4B_P5_CI_AMENDMENT.json","multiscale_amendment_sha256")):
        if hashlib.sha256((PIN.parent/path).read_bytes()).hexdigest()!=x[key]:raise ValueError("experiment pin drift")
    return x
def translate(raw,track,env,now):
    x=validate_manifest()
    if track not in SCOPES:raise ValueError("track")
    expected_env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":x["repository"],"GITHUB_REF":"refs/heads/"+x["branch"],"RUNNER_ENVIRONMENT":"github-hosted"}
    if any(env.get(k)!=v for k,v in expected_env.items()):raise ValueError("manual research branch gate")
    a=json.loads(raw)
    if not isinstance(a,dict) or set(a)!=FIELDS or a["schema"]!="wawp-shared-existing-authorization-v1":raise ValueError("scope schema")
    if not isinstance(a["scope"],list) or not a["scope"] or len(a["scope"])!=len(set(a["scope"])) or not set(a["scope"])<=SCOPES or track not in a["scope"]:raise ValueError("experiment scope")
    for k in ("approved_by","authorization_reference"):
        if not isinstance(a[k],str) or not a[k].strip() or len(a[k])>300 or a[k] in ("AUTHORIZED_APPROVER","ACTUAL_APPROVAL_REFERENCE","PLACEHOLDER"):raise ValueError("actual authorization reference required")
    for k in ("temporary_ci_processing_approved","public_aggregate_release_approved","no_production_changes","no_locked_atmospheric_access"):
        if a[k] is not True:raise ValueError("permission scope")
    if type(a["public_archive_requests_approved"]) is not bool or (track=="multiscale_p6" and a["public_archive_requests_approved"] is not True):raise ValueError("public archive permission")
    expiry=dt.datetime.fromisoformat(a["expires_utc"])
    if expiry.tzinfo is None or not now<expiry<=now+dt.timedelta(days=30):raise ValueError("approval validity")
    common={k:a[k] for k in ("approved_by","authorization_reference","expires_utc","temporary_ci_processing_approved","public_aggregate_release_approved","no_production_changes")}
    if track=="historical_6b":
        from scripts.research_historical_robustness import gate
        v=dict(common,schema="wawp-6b-ci-approval-v1",protocol_sha256=x["historical_protocol_sha256"],no_locked_atmospheric_access=True)
        gate(json.dumps(v),x["historical_protocol_sha256"],env,now)
        return "WAWP_RESEARCH_6B_CI_APPROVAL",v
    from scripts.research_ci_pilot import check_ci_approval
    v=dict(common,schema="wawp-p5-ci-approval-v1",amendment_sha256=x["multiscale_amendment_sha256"],pilot_sha256=x["pilot_sha256"],public_archive_requests_approved=a["public_archive_requests_approved"],no_locked_access=True)
    check_ci_approval(json.dumps(v),x["multiscale_amendment_sha256"],now,env)
    return "WAWP_RESEARCH_PILOT_CI_APPROVAL",v
def main():
    p=argparse.ArgumentParser();p.add_argument("--track",choices=sorted(SCOPES));p.add_argument("--readiness",action="store_true");a,rest=p.parse_known_args()
    try:
        validate_manifest()
        if a.readiness:
            if a.track or rest:raise ValueError("readiness arguments")
            print("Shared scope manifest verified; no real data accessed.");return
        if a.track is None or len(rest)<2 or rest[0]!="--mode" or rest[1] not in ("gate","execute"):raise ValueError("scope mode")
        raw=os.environ.pop("WAWP_RESEARCH_SCOPE","")
        name,v=translate(raw,a.track,os.environ,dt.datetime.now(dt.timezone.utc))
        os.environ[name]=json.dumps(v);sys.argv=[sys.argv[0],*rest]
        # Translate the actual custodian-supplied scope in memory only; never write or log secret.
        if a.track=="historical_6b":
            from scripts.research_historical_robustness import main as run
        else:
            from scripts.research_ci_pilot import main as run
        try:run()
        finally:os.environ.pop(name,None)
    except Exception:
        print("Shared research scope absent, expired or outside authorization; no access.",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
