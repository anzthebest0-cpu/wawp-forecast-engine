"""Publish allowlisted workflow metadata and counts-only shadow readiness.
Never include forecasts, observations, raw logs, credentials or private files."""
import json,os,subprocess,sys,tempfile
from datetime import datetime,timezone
from pathlib import Path
if __package__:
    from .titan_refresh_health import download_record, latest_completed, read_json, validated_record
else:
    from titan_refresh_health import download_record, latest_completed, read_json, validated_record

def api(path):
    return json.loads(subprocess.check_output(["gh","api","repos/"+os.environ["GITHUB_REPOSITORY"]+"/"+path],text=True,stderr=subprocess.DEVNULL,timeout=45))
def compact(r):
    return {k:r.get(k) for k in ("id","status","conclusion","event","updated_at")} if r else None
def matching(o):
    keys=("matched","future_valid","awaiting_awos","before_awos_archive","missing_awos_hour","invalid_or_unavailable_observation","no_awos_archive","total","elapsed")
    raw=o.get("matching")
    if not isinstance(raw,dict):return None
    values={k:raw.get(k) if type(raw.get(k)) is int and raw[k]>=0 else None for k in keys}
    if None in values.values():return None
    if sum(values[k] for k in keys[:-2])!=values["total"] or values["total"]-values["future_valid"]!=values["elapsed"]:return None
    return values


def main(out,local_health=None):
    d={"schema":1,"as_of_utc":datetime.now(timezone.utc).isoformat(),"runs":dict.fromkeys(("rolling","rolling_success","scheduled","archive","restore","r2_trial","publication","shadow","point_refresh")),"shadow":None,"refresh_health":None}
    try:
        if local_health:
            d["refresh_health"]=validated_record(read_json(Path(local_health)),int(os.environ["GITHUB_RUN_ID"]),int(os.environ["GITHUB_RUN_ATTEMPT"]))
        else:
            d["refresh_health"]=download_record(latest_completed())
    except Exception:
        print("TITAN_REFRESH_HEALTH_UNAVAILABLE",flush=True)
    try:
        # Query per-workflow so frequently scheduled monitors cannot crowd older evidence
        # out of the global runs page. Missing metadata stays unknown independently.
        def select(workflow,event=None,success=False,exclude=None):
            query="?branch=main&per_page="+("2" if exclude is not None else "1")
            if event:query+="&event="+event
            if success:query+="&status=success"
            try:
                rows=api("actions/workflows/"+workflow+"/runs"+query)["workflow_runs"]
                return next((r for r in rows if r.get("head_branch")=="main" and r.get("id")!=exclude and (event is None or r.get("event")==event) and (not success or r.get("conclusion")=="success")),None)
            except Exception:return None
        for k,workflow in [("rolling","titan_rolling_refresh.yml"),("archive","titan_private_numeric_archive.yml"),("restore","titan_numeric_restore.yml"),("r2_trial","titan_r2_trial.yml"),("publication","wawp_publish_model_preview.yml"),("shadow","wawp_shadow_research.yml"),("point_refresh","wawp_model_only_refresh.yml")]:
            d["runs"][k]=compact(select(workflow,exclude=int(os.environ["GITHUB_RUN_ID"]) if k=="publication" else None))
        d["runs"]["scheduled"]=compact(select("titan_rolling_refresh.yml","schedule"))
        d["runs"]["rolling_success"]=compact(select("titan_rolling_refresh.yml",success=True))
        s=select("wawp_shadow_research.yml",success=True)
        if s:
            name=f"shadow-research-status-{s['id']}-{s['run_attempt']}"
            with tempfile.TemporaryDirectory() as td:
                subprocess.run(["gh","run","download",str(s["id"]),"--name",name,"--dir",td],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
                x=json.loads((Path(td)/"status.json").read_text())
            if x.get("status")!="research_only_no_promotion":raise ValueError("Unexpected research status")
            counts=("source_models","raw_rows","candidate_rows","pending_or_unobserved_rows","scored_groups")
            ic=("issued_vectors","pending_or_unobserved_vectors","verified_vectors","all_three_fits_active_vectors","distinct_verified_days","distinct_wet_valid_times","distinct_all_fits_active_days","distinct_all_fits_active_wet_times","current_cycle_vectors","current_cycle_all_fits_active")
            def count(o,k):
                v=o.get(k);return v if type(v) is int and v>=0 else None
            init=datetime.fromisoformat(x["initialization_utc"]);assert init.utcoffset() is not None
            last_obs=None
            raw_obs=x.get("latest_training_observation_utc")
            if isinstance(raw_obs,str):
                try:
                    t=datetime.fromisoformat(raw_obs)
                    if t.utcoffset() is not None:last_obs=t.astimezone(timezone.utc).isoformat()
                except ValueError:pass
            i=x.get("integrated",{})
            d["shadow"]={"run":s["id"],"initialization_utc":init.astimezone(timezone.utc).isoformat(),"awos_freshness_gate_passed":x.get("awos_freshness_gate_passed") is True,"latest_training_observation_utc":last_obs,"matching":matching(x),**{k:count(x,k) for k in counts},"integrated":{"matching":matching(i),**{k:count(i,k) for k in ic},"review_minimum_sample_met":i.get("review_minimum_sample_met") is True}}
    except Exception:
        print("TITAN_READINESS_PARTIAL: workflow metadata or counts-only artifact unavailable; no skill inferred",flush=True)
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(d,sort_keys=True,allow_nan=False))
    print("TITAN_WORKFLOW_READINESS_WRITTEN",flush=True)
if __name__=="__main__":main(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else None)


