"""One-time historical request; no standing permission, no live activation."""
import argparse,json,os,subprocess,sys,shutil
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime,timezone
REQUEST=Path("audit/local_weather_signatures/POST_ASTRA_HISTORICAL_REQUEST_20261213.json")
EXPECTED=json.loads("{\"schema\":\"wawp-post-astra-historical-request-v1\",\"parent_sha\":\"143bca3cfe94c7d92a4494c73e937680773bf9df\",\"commit_message\":\"Execute one bounded post-Astra historical calibration and lag comparison\",\"scope\":[\"existing_original_hourly_and_minute_observations\",\"existing_original_nwp_cycle_bundles\",\"existing_verified_checkpoint\"],\"basis\":\"user_confirmed_next_actual_historical_experiments_under_existing_scope\",\"institutional_authority_independently_verified\":false,\"temporary_only\":true,\"restricted_aggregate_release_only\":true,\"no_production_changes\":true,\"no_locked_atmospheric_access\":true,\"no_new_provider_calls\":true}")
def gate():
    def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
    p=git("rev-parse","HEAD^");head=git("rev-parse","HEAD")
    if json.loads(REQUEST.read_text())!=EXPECTED or p!=EXPECTED["parent_sha"] or git("log","-1","--format=%B")!=EXPECTED["commit_message"] or git("diff","--diff-filter=A","--name-only",p,head,"--",str(REQUEST))!=str(REQUEST):raise ValueError("request identity")
    expected={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"anzthebest0-cpu/wawp-forecast-engine","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":"WAWP Post-Astra Historical Parallel Replay","GITHUB_SHA":head}
    if any(os.environ.get(k)!=v for k,v in expected.items()):raise ValueError("execution identity")
def a_run(w):
    from scripts.research_astra_lagged import collect_from_approved_archives,compare
    data,qc=collect_from_approved_archives(w/"drive",w/"release",w/"checkpoint.db.zst")
    return {"schema":"wawp-lag-comparison-development-v1","scope":"2025_train_selection_only","receipt_verified":False,"qc":qc,"results":{k:compare(v) for k,v in data.items()},"locked_atmospheric_pairs_accessed":0}
def b_run(w):
    from scripts.research_astra_joint_replay import rows_from_approved_archives,analyze
    folder=w/"joint-obs";folder.mkdir()
    for p in (w/"drive").glob("000HLY.*.dat"):
        if "202604"<=p.name.split(".")[1]<="202611":shutil.copyfile(p,folder/p.name)
    rows=rows_from_approved_archives(w/"historical",folder,w/"checkpoint.db.zst")
    if not rows:raise ValueError("no joint rows")
    return analyze(rows,datetime(2026,5,15,tzinfo=timezone.utc))
def main():
    p=argparse.ArgumentParser();p.add_argument("--gate",action="store_true");p.add_argument("--work",type=Path);p.add_argument("--out",type=Path);a=p.parse_args()
    try:
        gate()
        if a.gate:print("Bounded one-time request verified");return
        a.out.mkdir(parents=True,exist_ok=False)
        with ProcessPoolExecutor(max_workers=2) as ex:
            jobs={ex.submit(fn,a.work):name for name,fn in (("lag",a_run),("joint",b_run))}
            failed=False
            for f in as_completed(jobs):
                name=jobs[f]
                try:
                    data=f.result()
                    with (a.out/(name+".json")).open("x") as stream:json.dump(data,stream,indent=2,allow_nan=False)
                    print(name+" aggregate prepared")
                except Exception:
                    failed=True;print(name+" failed; private details withheld",file=sys.stderr)
            if failed:raise ValueError("one or more tracks failed")
    except Exception:
        print("Request blocked or historical processing failed; private details withheld",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
