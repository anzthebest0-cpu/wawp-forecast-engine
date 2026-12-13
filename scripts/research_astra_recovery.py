"""Bounded one-shot recovery. Only allowlisted diagnostic stages enter public logs."""
import argparse,hashlib,json,os,re,subprocess,sys
from pathlib import Path
from datetime import datetime,timezone
REQUEST=Path("audit/local_weather_signatures/POST_ASTRA_RECOVERY_REQUEST_20261213.json")
EXPECTED=json.loads("{\"schema\":\"wawp-post-astra-recovery-v1\",\"parent_sha\":\"4448c20c5134d73866bce51da282c28a86f64f9a\",\"failed_run\":49038291507,\"commit_message\":\"Isolate historical replay retrieval and expose sanitized diagnostic stages\",\"tracks\":[\"lag\",\"joint\"],\"basis\":\"user_confirmed_corrected_historical_replay_same_scope\",\"institutional_authority_independently_verified\":false,\"temporary_only\":true,\"restricted_aggregate_release_only\":true,\"no_production_changes\":true,\"no_locked_atmospheric_access\":true,\"no_new_provider_calls\":true}")
STAGES=("gate","tools","credentials","drive_inventory","release_inventory","station_plan","nwp_inventory","nwp_plan","checkpoint_inventory","checkpoint_plan","drive_transfer","release_transfer","station_integrity","nwp_transfer","nwp_integrity","checkpoint_transfer","checkpoint_integrity","analysis","aggregate")
CHECKPOINT_SHA="96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa"
CHECKPOINT="wawp:checkpoints/wawp_forecasts-45206519366-1.db.zst"
def gate():
    def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
    p=git("rev-parse","HEAD^");head=git("rev-parse","HEAD")
    if json.loads(REQUEST.read_text())!=EXPECTED or p!=EXPECTED["parent_sha"] or git("log","-1","--format=%B")!=EXPECTED["commit_message"] or git("diff","--diff-filter=A","--name-only",p,head,"--",str(REQUEST))!=str(REQUEST):raise ValueError("request identity")
    required={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"anzthebest0-cpu/wawp-forecast-engine","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":"WAWP Post-Astra Isolated Historical Recovery","GITHUB_SHA":head}
    if any(os.environ.get(k)!=v for k,v in required.items()):raise ValueError("execution identity")
def select(rows,track,source):
    name,size=("Name","Size") if source=="drive" else ("name","size")
    out=[]
    for x in rows:
        n=x[name]
        h=re.fullmatch(r"000HLY\.(\d{6})\.dat",n)
        m=re.fullmatch(r"000OneMinute\.(\d{8})\.dat",n)
        ok=(h and ("202412"<=h[1]<="202601" if track=="lag" else "202604"<=h[1]<="202611")) or (track=="lag" and m and "20241231"<=m[1]<="20260101")
        if ok:
            if type(x[size]) is not int or x[size]<=0:raise ValueError("size")
            out.append(x)
    if len({x[name] for x in out})!=len(out):raise ValueError("duplicate")
    return out
def station_plan(drive,release,track):
    d=select(drive,track,"drive");r=select(release,track,"release")
    db=sum(x["Size"] for x in d);rb=sum(x["size"] for x in r)
    if db>100_000_000 or db+rb>130_000_000:raise ValueError("station cap")
    names={x["Name"] for x in d}|{x["name"] for x in r}
    if track=="lag" and sum(n.startswith("000OneMinute.") for n in names)<250:raise ValueError("insufficient combined minute inventory")
    if track=="joint" and not any(x["Name"].startswith("000HLY.") for x in d):raise ValueError("no original hourly observations")
    return d,r
def nwp_plan(rows):
    out=[]
    for x in rows:
        m=re.fullmatch(r"single-runs-(\d{8})-(\d{8})-.+\.zip",x["Name"])
        if m and m[1]>="20260401" and m[2]<="20261130":
            if Path(x["Name"]).name!=x["Name"] or type(x["Size"]) is not int or x["Size"]<=0:raise ValueError("bundle identity")
            out.append(x)
    if not 100<=len(out)<=160 or len({x["Name"] for x in out})!=len(out):raise ValueError("bundle count")
    if sum(x["Size"] for x in out)>300_000_000:raise ValueError("NWP cap")
    return out
def digest(p,alg):
    with p.open("rb") as f:return hashlib.file_digest(f,alg).hexdigest()
def integrity(folder,rows,source):
    for row in rows:
        n,k=("Name","Size") if source=="drive" else ("name","size")
        p=folder/row[n]
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=row[k]:raise ValueError("size mismatch")
        md5=(row.get("Hashes") or {}).get("MD5") if source=="drive" else None
        if md5 and digest(p,"md5")!=md5:raise ValueError("MD5 mismatch")
def run(track,w,out,mode):
    stage="gate"
    def mark(s):
        nonlocal stage
        if s not in STAGES:raise ValueError("unknown stage")
        stage=s;print("START "+s,flush=True)
    def done():print("PASS "+stage,flush=True)
    def cmd(args,as_json=False):
        # Never emit provider messages, file paths, raw outputs or secret values.
        with (w/"private.log").open("ab") as log:
            p=subprocess.run(args,stdout=subprocess.PIPE if as_json else log,stderr=log,check=True)
        return json.loads(p.stdout) if as_json else None
    def transfer(remote,folder,rows):
        if not rows:return
        folder.mkdir(exist_ok=True)
        names=w/(folder.name+".txt")
        names.write_text("\n".join(x["Name"] for x in rows)+"\n")
        cmd(["rclone","copy",remote,str(folder),"--files-from",str(names),"--transfers","4","--checkers","4","--retries","2","--log-level","ERROR"])
    try:
        gate();done()
        if mode=="gate":return
        if track not in EXPECTED["tracks"]:raise ValueError("track")
        w.mkdir(mode=0o700,parents=True,exist_ok=True)
        for d in ("drive","release","historical"):(w/d).mkdir(mode=0o700,exist_ok=True)
        if mode=="retrieve":
            mark("tools");cmd(["sudo","apt-get","update","-qq"]);cmd(["sudo","apt-get","install","-y","rclone","zstd"]);done()
            mark("credentials")
            raw=os.environ.pop("WAWP_RCLONE_CONFIG","")
            if not raw or not os.environ.get("WAWP_ARCHIVE_FOLDER_ID"):raise ValueError("missing credential")
            config=w/"rclone.conf";config.write_text(raw);config.chmod(0o600)
            os.environ["RCLONE_CONFIG"]=str(config);os.environ["RCLONE_CONFIG_WAWP_ROOT_FOLDER_ID"]=os.environ["WAWP_ARCHIVE_FOLDER_ID"];done()
            mark("drive_inventory");d=cmd(["rclone","lsjson","wawp:awos-inbox","--files-only","--hash"],True);done()
            mark("release_inventory")
            rel=cmd(["gh","release","view","awos-inbox","--repo",os.environ["GITHUB_REPOSITORY"],"--json","assets"],True)["assets"] if track=="lag" else []
            done()
            mark("station_plan");d,rel=station_plan(d,rel,track);done()
            n=[]
            if track=="joint":
                mark("nwp_inventory");n=cmd(["rclone","lsjson","wawp:historical-single-runs","--files-only","--hash"],True);done()
                mark("nwp_plan");n=nwp_plan(n);done()
            mark("checkpoint_inventory");cp=cmd(["rclone","lsjson",CHECKPOINT,"--stat"],True);done()
            mark("checkpoint_plan")
            if type(cp.get("Size")) is not int or not 0<cp["Size"]<=250_000_000 or cp.get("IsDir") is not False:raise ValueError("checkpoint cap or identity")
            done()
            mark("drive_transfer");transfer("wawp:awos-inbox",w/"drive",d);done()
            mark("release_transfer")
            if rel:
                args=["gh","release","download","awos-inbox","--repo",os.environ["GITHUB_REPOSITORY"],"--dir",str(w/"release")]
                for x in rel:args.extend(["--pattern",x["name"]])
                cmd(args)
            done()
            mark("station_integrity");integrity(w/"drive",d,"drive");integrity(w/"release",rel,"release");done()
            if track=="joint":
                mark("nwp_transfer");transfer("wawp:historical-single-runs",w/"historical",n);done()
                mark("nwp_integrity");integrity(w/"historical",n,"drive");done()
            mark("checkpoint_transfer");cmd(["rclone","copyto",CHECKPOINT,str(w/"checkpoint.db.zst"),"--log-level","ERROR"]);done()
            mark("checkpoint_integrity")
            if digest(w/"checkpoint.db.zst","sha256")!=CHECKPOINT_SHA:raise ValueError("checkpoint hash")
            done();config.unlink();return
        mark("analysis")
        if track=="lag":
            from scripts.research_astra_historical_once import a_run
            result=a_run(w)
        else:
            from scripts.research_astra_joint_replay import rows_from_approved_archives,analyze
            rows=rows_from_approved_archives(w/"historical",w/"drive",w/"checkpoint.db.zst")
            if not rows:raise ValueError("no common rows")
            result=analyze(rows,datetime(2026,5,15,tzinfo=timezone.utc))
        done();mark("aggregate");out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("x") as f:json.dump(result,f,indent=2,allow_nan=False)
        done()
    except Exception:
        print("FAIL "+stage,flush=True)
        raise SystemExit(1) from None
def main():
    p=argparse.ArgumentParser();p.add_argument("--track",choices=("lag","joint"),required=True);p.add_argument("--mode",choices=("gate","retrieve","analyze"),required=True);p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    run(a.track,a.work,a.out,a.mode)
if __name__=="__main__":main()
