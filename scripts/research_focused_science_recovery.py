"""Bounded one-shot recovery. Only allowlisted diagnostic stages enter public logs."""
import argparse,hashlib,json,os,re,subprocess,sys,time
from pathlib import Path
from datetime import datetime,timezone
WORKFLOW=Path(".github/workflows/wawp_focused_science_recovery.yml")
EXPECTED={"tracks":["lag","joint"],"commit_message":"Execute one bounded sequential research transfer recovery"}
STAGES=("gate","tools","credentials","drive_inventory","release_inventory","station_plan","nwp_inventory","nwp_plan","checkpoint_inventory","checkpoint_plan","drive_transfer","release_transfer","station_integrity","nwp_transfer","nwp_integrity","checkpoint_transfer","checkpoint_integrity","analysis","aggregate")
CHECKPOINT_SHA="96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa"
CHECKPOINT="wawp:checkpoints/wawp_forecasts-45206519366-1.db.zst"
def gate():
    def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
    p=git("rev-parse","HEAD^");head=git("rev-parse","HEAD")
    if git("log","-1","--format=%B")!=EXPECTED["commit_message"] or git("diff","--diff-filter=A","--name-only",p,head)!=str(WORKFLOW):raise ValueError("one-time workflow identity")
    required={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"anzthebest0-cpu/wawp-forecast-engine","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":"WAWP Focused Research Transfer Recovery","GITHUB_SHA":head}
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
    def category(raw):
        s=raw.lower()
        if any(k in s for k in ("ratelimitexceeded","userratelimitexceeded","rate limit","too many requests","429")):return "rate_limit"
        if any(k in s for k in ("downloadquotaexceeded","quota exceeded","daily limit","storage quota")):return "quota"
        if any(k in s for k in ("401 unauthorized","invalid_grant","403 forbidden","permission denied","insufficient permissions","access denied")):return "access"
        if any(k in s for k in ("connection reset","connection refused","unexpected eof","i/o timeout","context deadline exceeded","tls handshake timeout","503 service unavailable","502 bad gateway","504 gateway timeout","500 internal server error")):return "transient_transport"
        if any(k in s for k in ("not found","404","object not found")):return "missing_source"
        return "unclassified"
    def cmd(args,as_json=False,retry=False,timeout=None):
        # Private raw stderr is never emitted or uploaded. Inspect only this invocation.
        for attempt in range(2 if retry else 1):
            logfile=w/"private.log"
            with logfile.open("ab") as log:
                offset=log.tell()
                try:
                    p=subprocess.run(args,stdout=subprocess.PIPE if as_json else log,stderr=log,check=False,timeout=timeout or (90 if as_json else 900))
                    code=p.returncode
                except subprocess.TimeoutExpired:
                    p=None;code=None
            if code==0:return json.loads(p.stdout) if as_json else None
            with logfile.open("rb") as log:
                log.seek(offset); raw=log.read(2_000_000).decode("utf-8",errors="replace")
            why="timeout" if code is None else category(raw)
            print("TRANSFER_DIAGNOSTIC stage="+stage+" category="+why+" attempt="+str(attempt+1)+" exit="+str(code),flush=True)
            if attempt==0 and retry and why in ("rate_limit","transient_transport","timeout"):
                time.sleep(20);continue
            raise ValueError("command_failed")
    def transfer(remote,folder,rows):
        if not rows:return
        folder.mkdir(exist_ok=True)
        ordered=sorted(rows,key=lambda x:x["Name"])
        # One transfer at a time, small manifests, bounded one retry only on
        # transient categories. rclone reuses already verified matching files.
        batches=[ordered[i:i+16] for i in range(0,len(ordered),16)]
        for j,batch in enumerate(batches,1):
            names=w/(folder.name+".txt")
            names.write_text("\\n".join(x["Name"] for x in batch)+"\\n")
            print("BATCH stage="+stage+" index="+str(j)+"/"+str(len(batches))+" files="+str(len(batch)),flush=True)
            cmd(["rclone","copy",remote,str(folder),"--files-from",str(names),"--transfers","1","--checkers","2","--retries","1","--low-level-retries","1","--tpslimit","4","--contimeout","20s","--timeout","90s","--log-level","ERROR"],retry=True,timeout=480)
            integrity(folder,batch,"drive")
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
            mark("checkpoint_transfer");cmd(["rclone","copyto",CHECKPOINT,str(w/"checkpoint.db.zst"),"--retries","1","--low-level-retries","1","--contimeout","20s","--timeout","90s","--log-level","ERROR"],retry=True,timeout=900);done()
            mark("checkpoint_integrity")
            if digest(w/"checkpoint.db.zst","sha256")!=CHECKPOINT_SHA:raise ValueError("checkpoint hash")
            done();config.unlink();return
        mark("analysis")
        from scripts.research_hour30_rainfall_focused import temperature,rainfall
        result=(rainfall if track=="lag" else temperature)(w)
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
