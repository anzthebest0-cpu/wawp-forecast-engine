"""P5/P6: explicitly authorized manual CI adapter; never automatic private-data processing."""
from __future__ import annotations
import argparse,datetime as dt,hashlib,json,os,sys,stat,math
from pathlib import Path
from scripts.research_pilot_readiness import checked_amendment,selected_inputs,Transport,aggregate_run,owner_dir,write_aggregate,AMENDMENT
from scripts.research_integrated_features import PROTOCOL_SHA,REAL_PILOT
from scripts.research_historical_extraction import Budget
from scripts.research_multiscale_inference import FEATURES
REPO="anzthebest0-cpu/wawp-forecast-engine"
REF="refs/heads/codex/local-weather-signature-research"
P4_SHA="3c265da5f5d039f366b1ee9ade524b4a0bfe1219c80fb9ed3636da8673c7c36a"
REFERENCE_SHA="f9e2cee89a15688d436ef3c809dff562bb88c29b2ea75ebf0e96cfd4ad812129"
APPROVAL_FIELDS={"schema","amendment_sha256","pilot_sha256","approved_by","authorization_reference","expires_utc","temporary_ci_processing_approved","public_aggregate_release_approved","public_archive_requests_approved","no_locked_access","no_production_changes"}
def validate_amendment(protocol,p4,p5):
    if checked_amendment(protocol,p4)!=P4_SHA:raise ValueError("P4 hash drift")
    raw=p5.read_bytes();m=json.loads(raw)
    checks={"schema":"wawp-p5-ci-pilot-amendment-v1","status":"candidate_requires_explicit_institutional_authorization","base_protocol_sha256":PROTOCOL_SHA,"p4_amendment_sha256":P4_SHA,"repository":REPO,"branch":REF.removeprefix("refs/heads/"),"execution":"manual_dispatch_only_github_hosted_ephemeral","visibility":"public","pilot_sha256":REAL_PILOT,"pilot_pairs":6,"locked_pairs":18,"transfer_cap_bytes":1300000000,"raw_station_minutes_cap_bytes":40000000,"public_reference_artifact_id":16534383136,"public_reference_zip_sha256":REFERENCE_SHA,"release":"only_authorized_primary_and_selected_secondary_aggregates_n_ge_5_no_IQR_no_pair_rows_no_dates","retention_days":7,"secret_name":"WAWP_RESEARCH_PILOT_CI_APPROVAL","environment":"wawp-research-pilot","no_production_changes":True,"no_durable_pair_storage":True,"locked_allowed":False,"default_real_execution":False}
    if m!=checks:raise ValueError("CI amendment contract")
    return hashlib.sha256(raw).hexdigest()
def check_ci_approval(raw,sha,now,env):
    if any(env.get(k)!=v for k,v in {"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":REPO,"GITHUB_REF":REF,"RUNNER_ENVIRONMENT":"github-hosted"}.items()):raise ValueError("manual GitHub-hosted branch gate")
    a=json.loads(raw)
    if not isinstance(a,dict) or set(a)!=APPROVAL_FIELDS or a["schema"]!="wawp-p5-ci-approval-v1" or a["amendment_sha256"]!=sha or a["pilot_sha256"]!=REAL_PILOT:raise ValueError("approval identity")
    for k in ("temporary_ci_processing_approved","public_aggregate_release_approved","public_archive_requests_approved","no_locked_access","no_production_changes"):
        if a[k] is not True:raise ValueError("approval scope")
    for k in ("approved_by","authorization_reference"):
        if not isinstance(a[k],str) or not a[k].strip() or len(a[k])>300:raise ValueError("approval reference")
    exp=dt.datetime.fromisoformat(a["expires_utc"])
    if exp.tzinfo is None or not now<exp<=now+dt.timedelta(days=30):raise ValueError("approval expiry")
    return True
def verify_reference_zip(path):
    if path.stat().st_size>3_000_000 or hashlib.sha256(path.read_bytes()).hexdigest()!=REFERENCE_SHA:raise ValueError("public reference archive digest")
def safe_scalar_summary(x):
    n=x["n"]
    if type(n) is not int or not 0<=n<=6:raise ValueError("sample count")
    if n<5:return {"n":n,"mean":None,"median":None}
    out={"n":n}
    for k in ("mean","median"):
        v=x[k]
        if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v):raise ValueError("summary scalar")
        out[k]=float(v)
    return out
def release_projection(report):
    # Public repository: explicit limited allowlist. Drop IQR, trajectories, small wind strata,
    # free text, timestamps, pair IDs, per-member values, proximity metrics and source hashes.
    if report["pairs"]!=6 or report["locked_pairs_accessed"]!=0 or set(report["primary"])!=set(FEATURES):raise ValueError("cohort release")
    if report["status"] not in ("exploratory_complete","incomplete_exploratory") or report["H4_reason"]!="metadata_unverified":raise ValueError("release status")
    if report["primary"][FEATURES[3]]["n"]!=0:raise ValueError("H4 gate")
    selected={"gfs|q700_saturation_deficit_gkg","gfs|omega700_Pas","gfs|omega500_Pas","gfs|shear850_500_ms","gfs|convergence850_s-1"}
    selected|={"local|"+f+"_"+tag for f in ("T","Td","RH","QNH","vpd_hPa") for tag in ("pre30","post10","post30")}
    selected|={f"sat|{o}|0|50|p10_K" for o in (-120,-90,-60,-30,0,30,60)}
    support_keys={"gfs_members","satellite_frames","potential_pre_anchor_frames","native_log_warnings"}
    failure_keys={"gfs_unavailable","satellite_unavailable","gfs_feature_unavailable"}
    return {"schema":"wawp-p6-ci-exploratory-release-v1","status":report["status"],"pairs":6,"complete_pairs":int(report["complete_pairs"]),"primary":{k:safe_scalar_summary(v) for k,v in report["primary"].items()},"secondary":{k:safe_scalar_summary(v) for k,v in report["secondary"].items() if k in selected and v["n"]>=5},"H4_reason":"metadata_unverified","support":{k:int(v) for k,v in report["support"].items() if k in support_keys},"failure_counts":{k:int(v) for k,v in report["failure_counts"].items() if k in failure_keys},"received_bytes":int(report["received_bytes"]),"reserved_bytes":int(report["reserved_bytes"]),"locked_pairs_accessed":0,"wind_regime_summaries_released":False,"interpretation":"descriptive exploratory only; no forecast skill, causal inference, or individual records"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=("readiness","gate","reference","execute"),required=True)
    for k in ("protocol","p4","p5"):p.add_argument("--"+k,type=Path,required=True)
    for k in ("work","reference","zip","out"):p.add_argument("--"+k,type=Path)
    a=p.parse_args()
    try:
        sha=validate_amendment(a.protocol,a.p4,a.p5)
        if a.mode=="readiness":
            print(json.dumps(dict(schema="wawp-p5-ci-readiness-v1",status="candidate_manual_gate_ready",amendment_sha256=sha,real_pilot_executed=False,locked_pairs_accessed=0,external_bytes=0,authorization_required=True,public_repository=True)),flush=True);return
        if a.mode in ("gate","execute"):
            check_ci_approval(os.environ.pop("WAWP_RESEARCH_PILOT_CI_APPROVAL",""),sha,dt.datetime.now(dt.timezone.utc),os.environ)
        if a.mode=="gate":print("Scoped authorization attestation validated.",flush=True);return
        if a.mode=="reference":
            verify_reference_zip(a.zip);print("Pinned public reference ZIP verified.",flush=True);return
        work=owner_dir(a.work)
        # All sources and intermediate outputs remain within the ephemeral owner-only tree.
        if a.out.exists() or a.out.is_symlink():raise ValueError("output exists")
        refs={"Himawari-8":a.reference/"20251015_himawari.npz","Himawari-9":a.reference/"20260415_himawari.npz"}
        verify_reference_zip(a.zip)
        import numpy as np
        for f in refs.values():
            with np.load(f,allow_pickle=False) as z:
                if any(z[k].shape!=(326,258) for k in ("latitude","longitude","brightness_temperature_k")) or np.isfinite(z["brightness_temperature_k"]).sum()!=82490:raise ValueError("reference shape")
        plans,days=selected_inputs(work,work/"private"/"eligible.json")
        t=Transport(plans,refs,Budget(AMENDMENT["transfer_cap_bytes"]))
        report=aggregate_run(plans,days,t)
        public=release_projection(report)
        write_aggregate(work/"release-approved.json",public)
        # Caller moves only this allowlisted file to artifact staging after successful validation.
        os.replace(work/"release-approved.json",a.out)
        print("Authorized restricted aggregate prepared.",flush=True)
        if public["status"]!="exploratory_complete":raise SystemExit(1)
    except Exception:
        print("P5/P6 blocked or failed; private details withheld.",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
