"""Read-only audit of previously published aggregate shadow status; no provider calls."""
import hashlib,json,sys,zipfile
from pathlib import Path
def check(path,out):
    if hashlib.sha256(path.read_bytes()).hexdigest()!="3d0568f094616fd51d81bffcd992d7aa5aa01219495b4e7e8a4fdfa355d250af":raise ValueError("artifact identity")
    with zipfile.ZipFile(path) as z:
        if z.namelist()!=["status.json"]:raise ValueError("artifact structure")
        s=json.loads(z.read("status.json"))
    m=s["matching"];a=s["source_acquisition"]
    if m["total"]!=m["elapsed"]+m["future_valid"] or m["elapsed"]!=sum(m[k] for k in ("matched","awaiting_awos","before_awos_archive","missing_awos_hour","invalid_or_unavailable_observation","no_awos_archive")):raise ValueError("denominator")
    coverage=m["matched"]/m["elapsed"] if m["elapsed"] else None
    gates={"complete_core":a["core_accepted"]==a["core_expected"]==7,"fresh_awos":s["awos_freshness_gate_passed"] is True,"nonzero_raw":s["raw_rows"]>0,"nonzero_candidate":s["candidate_rows"]>0,"legacy_elapsed_match_floor":coverage is not None and coverage>=.8}
    # These are diagnostic screens, not the new protocol's scheduled paired coverage.
    result=dict(status="blocked",historical_status_source="existing_shadow_aggregate_only",source_run_id=49044539006,
      source_artifact_id=16647791688,checks=gates,core_accepted=a["core_accepted"],missing_core=a["missing_core"],failed_retry=a["retried_models"],recovered=a["recovered_models"],
      raw_rows=s["raw_rows"],candidate_rows=s["candidate_rows"],matched=m["matched"],elapsed=m["elapsed"],awaiting_awos=m["awaiting_awos"],legacy_match_fraction=coverage,
      structural_blockers=["first observation receipt not independently recorded in monthly AWOS export","existing shadow schedule has no reserved collection time before proposed +8h20 witness deadline","source receipt provenance in old runner not equivalent to independent witness","new Hour30 candidate not deployed in legacy shadow runner","external authority and custodian pending"],
      limits=["One existing run snapshot, not new data collection","No actual provider error detail beyond validation_rejected","Legacy matched fraction is not prospective scheduled denominator","No automatic live activation even if all screens pass"])
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+"\n")
if __name__=="__main__":check(Path(sys.argv[1]),Path(sys.argv[2]))
