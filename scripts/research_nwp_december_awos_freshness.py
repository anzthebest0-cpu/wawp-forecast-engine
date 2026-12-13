"""One original December export, temporary aggregate-only freshness QC."""
import collections,datetime as dt,hashlib,json,os,subprocess,sys
from pathlib import Path
from src.shadow_research import read_obs,scalar,PARAMS
UTC=dt.timezone.utc
NAME="000HLY.202612.dat"
REMOTE="wawp:awos-inbox/"+NAME
CAP=1_000_000
def summarize(obs,now):
    start=dt.datetime(2026,12,1,tzinfo=UTC);end=min(now.replace(minute=0,second=0,microsecond=0),dt.datetime(2026,12,31,23,tzinfo=UTC))
    hours=int((end-start).total_seconds()//3600)+1
    good={t:r for t,r in obs.items() if start<=t<=end}
    counts={};ages={}
    for k in PARAMS:
        times=[t for t,r in good.items() if scalar(r.get(k),k) is not None]
        counts[k]=len(times)
        ages[k]=round((now-max(times)).total_seconds()/3600,1) if times else None
    newest=round((now-max(good)).total_seconds()/3600,1) if good else None
    days=collections.Counter(t.day for t in good)
    return dict(expected_elapsed_hours=hours,unique_elapsed_rows=len(good),row_coverage=len(good)/hours if hours>0 else None,
                future_rows_excluded=len(obs)-len(good),latest_row_age_h=newest,days_with_rows=len(days),fully_populated_utc_days=sum(n==24 for n in days.values()),
                valid_field_counts=counts,latest_valid_field_age_h=ages,passes_48h_row_freshness=newest is not None and newest<=48,
                passes_48h_temperature_freshness=ages["temperature_2m"] is not None and ages["temperature_2m"]<=48)
def run(w,out):
    if any(os.environ.get(k)!=v for k,v in {"GITHUB_EVENT_NAME":"push","GITHUB_RUN_ATTEMPT":"1","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","GITHUB_WORKFLOW":"WAWP Native GFS and December AWOS Freshness"}.items()):raise ValueError("execution gate")
    w.mkdir(mode=0o700,parents=True,exist_ok=True);cfg=w/"rclone.conf";f=w/NAME
    config=os.environ.pop("WAWP_RCLONE_CONFIG","");root=os.environ.pop("WAWP_ARCHIVE_FOLDER_ID","")
    if not config or not root:raise ValueError("credentials")
    cfg.write_text(config);cfg.chmod(0o600);os.environ["RCLONE_CONFIG"]=str(cfg);os.environ["RCLONE_CONFIG_WAWP_ROOT_FOLDER_ID"]=root
    stage="stat"
    try:
        def stat():
            p=subprocess.run(["rclone","lsjson",REMOTE,"--stat","--hash"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=60)
            x=json.loads(p.stdout)
            if type(x.get("Size")) is not int or not 0<x["Size"]<=CAP or x.get("IsDir") is not False:raise ValueError("file cap")
            return x
        x=stat();stage="transfer"
        subprocess.run(["rclone","copyto",REMOTE,str(f),"--log-level","ERROR","--max-transfer",str(CAP),"--cutoff-mode","hard","--retries","1"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=90)
        stage="integrity";y=stat()
        if f.is_symlink() or f.stat().st_size!=x["Size"] or y["Size"]!=x["Size"] or x.get("ModTime")!=y.get("ModTime"):raise ValueError("unstable file")
        a=(x.get("Hashes") or {}).get("MD5");b=(y.get("Hashes") or {}).get("MD5")
        if a!=b or (a and hashlib.md5(f.read_bytes()).hexdigest()!=a):raise ValueError("hash")
        stage="parse";obs,_=read_obs(w)
        stage="aggregate";result=summarize(obs,dt.datetime.now(UTC))
        result.update(status="bounded_original_export_QC",source_month="202612",file_bytes=x["Size"],md5_checked=bool(a),file_contents_retrieved=1,raw_rows_exported=0,limits=["Freshness is observation valid time, not independent first receipt","No original data stored, overwritten, or merged","No station-side backup access or institutional approval inferred","Age and coverage only; no exact observation timestamps or values"])
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
        print("PASS aggregate",flush=True)
    except Exception:
        print("FAIL "+stage,flush=True);raise SystemExit(1) from None
    finally:cfg.unlink(missing_ok=True);f.unlink(missing_ok=True)
if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]))
