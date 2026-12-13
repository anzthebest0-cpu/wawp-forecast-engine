"""Original hourly audit; no station rows or daily timestamps leave the runner."""
import argparse,calendar,collections,datetime as dt,hashlib,json,math,os,re,subprocess
from pathlib import Path
REQUEST=Path("audit/local_weather_signatures/NWP_VALIDATION_RECONCILE_RECOVERY_REQUEST_20261213.json")
EXPECTED=json.loads("{\"schema\":\"wawp-validation-reconciliation-recovery-v1\",\"parent_sha\":\"8de9c0faf3b90bc38ae91781a477b46cde3a7f5b\",\"commit_message\":\"Correct AWOS reconciliation aggregate output and regression test conflicts\",\"basis\":\"user_approved_correction_of_failed_aggregate_same_scope\",\"scope\":\"previously_processed_hourly_202604_202611_and_pinned_checkpoint_only\",\"institutional_authority_independently_verified\":false,\"temporary_only\":true,\"no_production_changes\":true,\"no_live_activation\":true,\"no_locked_atmospheric_access\":true}")
UTC=dt.timezone.utc
START="202604";END="202611"
def gate():
    def git(*a):return subprocess.check_output(["git",*a],text=True).strip()
    head=git("rev-parse","HEAD")
    if json.loads(REQUEST.read_text())!=EXPECTED or git("rev-parse","HEAD^")!=EXPECTED["parent_sha"] or git("log","-1","--format=%B")!=EXPECTED["commit_message"] or git("diff","--diff-filter=A","--name-only",EXPECTED["parent_sha"],head,"--",str(REQUEST))!=str(REQUEST):raise ValueError("gate")
    exp={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","GITHUB_REPOSITORY":"anzthebest0-cpu/wawp-forecast-engine","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":"WAWP Validation Reconciliation Recovery","GITHUB_SHA":head,"RUNNER_ENVIRONMENT":"github-hosted"}
    if any(os.environ.get(k)!=v for k,v in exp.items()):raise ValueError("execution identity")
def month_range():
    for y in range(2021,2027):
        for m in range(1,13):
            k=f"{y}{m:02}"
            if k<="202611":yield k
def inventory(rows,source):
    name,size=("Name","Size") if source=="drive" else ("name","size")
    result={}
    for x in rows:
        m=re.fullmatch(r"000HLY\.(\d{6})\.dat",x[name])
        if m and "202101"<=m[1]<="202611":
            if type(x[size]) is not int or x[size]<=0:raise ValueError("invalid size")
            if m[1] in result:raise ValueError("duplicate inventory")
            result[m[1]]=x
    return result
def summarize(obs,k):
    from src.shadow_research import scalar
    y,m=int(k[:4]),int(k[4:]);n=calendar.monthrange(y,m)[1]*24
    s=dt.datetime(y,m,1,tzinfo=UTC);hours=[s+dt.timedelta(hours=j) for j in range(n)]
    vals={t:scalar(obs.get(t,{}).get("precipitation"),"precipitation") for t in hours}
    # UTC-aligned 6h interval ending at 00/06/12/18; preceding-month hours
    # permitted only when validated original source data exist.
    complete=wet=0;dates=set()
    for t in hours:
        if t.hour%6:continue
        z=[scalar(obs.get(t-dt.timedelta(hours=j),{}).get("precipitation"),"precipitation") for j in range(6)]
        if None in z:continue
        complete+=1
        if sum(z)>=1:wet+=1;dates.add((t+dt.timedelta(hours=8)).date())
    valid=sum(v is not None for v in vals.values())
    return dict(expected_hours=n,valid_rain_hours=valid,missing_or_invalid_hours=n-valid,
                coverage=valid/n,wet_hours_ge_0_1=sum(v is not None and v>=.1 for v in vals.values()),
                expected_six_hour_ends=n//6,complete_six_hour_ends=complete,wet_six_hour_ends_ge1=wet,
                distinct_wet_wita_dates=len(dates),coverage_screen_pass=valid/n>=.9 and complete/(n//6)>=.9)
def compare(a,b):
    from src.retrospective_observations import COLUMNS
    overlap=set(a)&set(b);q={}
    for k in COLUMNS:
        x=collections.Counter()
        for t in overlap:
            u,v=a[t].get(k),b[t].get(k)
            u=u if type(u) in (int,float) and math.isfinite(u) else None
            v=v if type(v) in (int,float) and math.isfinite(v) else None
            if u is None and v is None:x["both_missing"]+=1
            elif u is None or v is None:x["one_missing"]+=1
            elif abs(u-v)<=1e-6:x["equal"]+=1
            else:x["different"]+=1
        q[k]=dict(x)
    return dict(overlap=len(overlap),only_a=len(set(a)-set(b)),only_b=len(set(b)-set(a)),fields=q)


def write_aggregate(output_path,obs,recovered,conflicts,sources,status,d,r):
    overall=compare(obs,recovered)
    equal_support=all(v.get("equal",0)>=24 and v.get("different",0)==0 for v in overall["fields"].values())
    for k,rows in sources.items():
        for src,source_rows in rows.items():
            q={t:v for t,v in recovered.items() if t.strftime("%Y%m")==k}
            conflicts[k][src+"_vs_checkpoint"]=compare(source_rows,q)
    months={}
    for k in month_range():
        q=dict(drive_file=k in d,release_file=k in r)
        if k<START:q["status"]="inventory_only" if k in d or k in r else "no_original_file_in_checked_sources"
        else:
            q["status"]=status.get(k,"no_original_file_in_checked_sources")
            if q["status"]=="parsed":q["original"]=summarize(obs,k)
            if any(t.strftime("%Y%m")==k for t in recovered):q["checkpoint_legacy"]=summarize(recovered,k)
        months[k]=q
    out=dict(schema="wawp-awos-reconciliation-v1",months=months,conflicts=conflicts,
        nonconflict_original_vs_checkpoint=overall,checkpoint_overlap_equal_support=equal_support,
        candidate_checkpoint_scope="legacy only; not independent original observations; do not fill original gaps or quarantine",
        notes=["No authority to choose conflicting source; both remain quarantined even if one matches checkpoint","Earlier monthly inventory only; no older file content retrieved","No raw rows, day timestamps, or source file hashes released; no merge or archive writes"])
    output_path.parent.mkdir(parents=True,exist_ok=True)
    output_path.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    return out


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--work",type=Path,required=True);parser.add_argument("--out",type=Path,required=True);args=parser.parse_args()
    w=args.work;output_path=args.out;stage="gate"
    def mark(s):
        nonlocal stage
        stage=s;print("START "+s,flush=True)
    def cmd(args,j=False):
        with (w/"private.log").open("ab") as f:
            p=subprocess.run(args,stdout=subprocess.PIPE if j else f,stderr=f,check=True)
        return json.loads(p.stdout) if j else None
    try:
        gate();w.mkdir(mode=0o700,parents=True,exist_ok=True)
        mark("credentials")
        cfg=w/"config";raw=os.environ.pop("WAWP_RCLONE_CONFIG","")
        if not raw or not os.environ.get("WAWP_ARCHIVE_FOLDER_ID"):raise ValueError("credentials")
        cfg.write_text(raw);cfg.chmod(0o600);os.environ["RCLONE_CONFIG"]=str(cfg);os.environ["RCLONE_CONFIG_WAWP_ROOT_FOLDER_ID"]=os.environ["WAWP_ARCHIVE_FOLDER_ID"]
        mark("inventory")
        d=inventory(cmd(["rclone","lsjson","wawp:awos-inbox","--files-only","--hash"],True),"drive")
        r=inventory(cmd(["gh","release","view","awos-inbox","--repo",os.environ["GITHUB_REPOSITORY"],"--json","assets"],True)["assets"],"release")
        dd={k:x for k,x in d.items() if START<=k<=END};rr={k:x for k,x in r.items() if START<=k<=END}
        if sum(x["Size"] for x in dd.values())+sum(x["size"] for x in rr.values())>20_000_000:raise ValueError("cap")
        mark("transfer")
        for n in ("drive","release","approved"):(w/n).mkdir()
        if dd:
            names=w/"names";names.write_text("\n".join(x["Name"] for x in dd.values())+"\n")
            cmd(["rclone","copy","wawp:awos-inbox",str(w/"drive"),"--files-from",str(names),"--transfers","4","--checkers","4","--retries","2","--log-level","ERROR"])
        if rr:
            args=["gh","release","download","awos-inbox","--repo",os.environ["GITHUB_REPOSITORY"],"--dir",str(w/"release")]
            for x in rr.values():args+=["--pattern",x["name"]]
            cmd(args)
        mark("integrity")
        import shutil,sqlite3
        from src.shadow_research import read_obs,scalar
        from src.retrospective_observations import COLUMNS,LOCATION,CHECKPOINT_SHA256
        def parse(path):
            p=w/"approved"/path.name;shutil.copyfile(path,p)
            try:return read_obs(w/"approved")[0]
            finally:p.unlink()
        obs={};conflicts={};status={};sources={}
        for k in sorted(set(dd)|set(rr)):
            rows={};paths={}
            for mapping,src,name,size in ((dd,"drive","Name","Size"),(rr,"release","name","size")):
                if k not in mapping:continue
                x=mapping[k];p=w/src/x[name]
                if not p.is_file() or p.is_symlink() or p.stat().st_size!=x[size]:raise ValueError("size")
                md5=(x.get("Hashes") or {}).get("MD5") if src=="drive" else None
                if md5 and hashlib.md5(p.read_bytes()).hexdigest()!=md5:raise ValueError("checksum")
                paths[src]=p
                try:rows[src]=parse(p)
                except Exception:rows[src]=None
            if any(v is None for v in rows.values()):status[k]="parser_rejected";continue
            if len(paths)==2 and paths["drive"].read_bytes()!=paths["release"].read_bytes():
                drive_rows,release_rows=rows["drive"],rows["release"];sources[k]=rows
                conflicts[k]=compare(drive_rows,release_rows);conflicts[k]["header_equal"]=paths["drive"].read_bytes().splitlines()[:4]==paths["release"].read_bytes().splitlines()[:4]
                status[k]="quarantined_conflict";continue
            data=next(iter(rows.values()))
            if not data:status[k]="empty";continue
            if set(obs)&set(data):raise ValueError("duplicate")
            obs.update(data);status[k]="parsed"
        mark("checkpoint_inventory")
        remote="wawp:checkpoints/wawp_forecasts-45206519366-1.db.zst"
        cp=cmd(["rclone","lsjson",remote,"--stat"],True)
        if type(cp.get("Size")) is not int or not 0<cp["Size"]<=250_000_000 or cp.get("IsDir") is not False:raise ValueError("checkpoint cap")
        mark("checkpoint_transfer")
        p=w/"checkpoint.db.zst";cmd(["rclone","copyto",remote,str(p),"--log-level","ERROR"])
        with p.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=CHECKPOINT_SHA256:raise ValueError("checkpoint hash")
        mark("checkpoint_decode")
        db=w/"checkpoint.db";cmd(["zstd","-d","--no-progress",str(p),"-o",str(db)])
        if db.stat().st_size>2_000_000_000:raise ValueError("decoded cap")
        recovered={}
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as conn:
            if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("sqlite")
            sql="SELECT obs_time,"+",".join(COLUMNS.values())+" FROM awos_observations WHERE location=? AND obs_time>=? AND obs_time<? ORDER BY obs_time"
            for row in conn.execute(sql,(LOCATION,"2026-04-01 00:00:00","2026-12-01 00:00:00")):
                t=dt.datetime.fromisoformat(row[0]);t=t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
                if t.minute or t.second or t.microsecond or t in recovered:raise ValueError("timestamp")
                recovered[t]=dict(zip(COLUMNS,row[1:]))
        mark("aggregate")
        write_aggregate(output_path,obs,recovered,conflicts,sources,status,d,r)
        cfg.unlink();print("PASS aggregate",flush=True)
    except Exception:
        print("FAIL "+stage,flush=True);raise SystemExit(1) from None
if __name__=="__main__":main()
