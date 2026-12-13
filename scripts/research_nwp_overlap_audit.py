"""Original hourly audit; no station rows or daily timestamps leave the runner."""
import argparse,calendar,collections,datetime as dt,hashlib,json,os,re,subprocess
from pathlib import Path
REQUEST=Path("audit/local_weather_signatures/NWP_OVERLAP_REQUEST_20261213.json")
EXPECTED=json.loads("{\"schema\":\"wawp-overlap-candidate-v1\",\"parent_sha\":\"7f7d306b00acc7a4326a7fafeb08af3b2c9ec5a3\",\"commit_message\":\"Audit observation overlap and consolidate candidates with bounded GFS decode\",\"basis\":\"user_approved_observation_first_audit_and_public_decode\",\"private_scope\":\"existing_original_hourly_202412_202611_only_earlier_filename_inventory_only\",\"institutional_authority_independently_verified\":false,\"temporary_only\":true,\"no_new_private_archive_periods\":true,\"no_production_changes\":true,\"no_locked_atmospheric_access\":true}")
UTC=dt.timezone.utc
START="202412";END="202611"
def gate():
    def git(*a):return subprocess.check_output(["git",*a],text=True).strip()
    head=git("rev-parse","HEAD")
    if json.loads(REQUEST.read_text())!=EXPECTED or git("rev-parse","HEAD^")!=EXPECTED["parent_sha"] or git("log","-1","--format=%B")!=EXPECTED["commit_message"] or git("diff","--diff-filter=A","--name-only",EXPECTED["parent_sha"],head,"--",str(REQUEST))!=str(REQUEST):raise ValueError("gate")
    exp={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REF":"refs/heads/codex/local-weather-signature-research","GITHUB_REPOSITORY":"anzthebest0-cpu/wawp-forecast-engine","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":"WAWP Observation Overlap and Candidate Consolidation","GITHUB_SHA":head,"RUNNER_ENVIRONMENT":"github-hosted"}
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
def main():
    a=argparse.ArgumentParser();a.add_argument("--work",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a=a.parse_args()
    w=a.work;stage="gate"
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
        import shutil
        from src.shadow_research import read_obs
        obs={};status={};headers=set()
        for k in sorted(set(dd)|set(rr)):
            paths=[]
            for mapping,src,name,size in ((dd,"drive","Name","Size"),(rr,"release","name","size")):
                if k not in mapping:continue
                x=mapping[k];p=w/src/x[name]
                if not p.is_file() or p.is_symlink() or p.stat().st_size!=x[size]:raise ValueError("size")
                md5=(x.get("Hashes") or {}).get("MD5") if src=="drive" else None
                if md5 and hashlib.md5(p.read_bytes()).hexdigest()!=md5:raise ValueError("checksum")
                paths.append(p)
            if len(paths)==2 and paths[0].read_bytes()!=paths[1].read_bytes():status[k]="source_conflict";continue
            # Isolate parser failures per month. No raw diagnostics in logs.
            temp=w/"approved";p=temp/paths[0].name;shutil.copyfile(paths[0],p)
            try:
                data,_=read_obs(temp)
                if not data:status[k]="empty";continue
                if set(obs)&set(data):raise ValueError("duplicate across months")
                raw=p.read_bytes().splitlines()
                headers.add(hashlib.sha256(b"\n".join(raw[1:4])).hexdigest())
                obs.update(data);status[k]="parsed"
            except Exception:status[k]="parser_rejected"
            finally:p.unlink()
        mark("aggregate")
        months={}
        for k in month_range():
            q=dict(drive_file=k in d,release_file=k in r)
            if k<START:q["status"]="inventory_only" if k in d or k in r else "no_original_file_in_checked_sources"
            else:
                q["status"]=status.get(k,"no_original_file_in_checked_sources")
                if q["status"]=="parsed":q.update(summarize(obs,k))
            months[k]=q
        out=dict(schema="wawp-observation-overlap-audit-v1",original_hourly_only=True,checkpoint_excluded=True,
                 older_period="inventory_only; no earlier original files downloaded",parsed_months=sum(x=="parsed" for x in status.values()),
                 header_signature_count=len(headers),months=months,notes=["UTC monthly counts; wet periods are distinct UTC-aligned six-hour ends not independent storms","90% completeness is a planning screen only; missingness, sensor/site compatibility and station authority must be reviewed","No original-file presence claim outside checked Drive/release sources; no date-level raw values"])
        a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2)+"\n")
        cfg.unlink();print("PASS aggregate",flush=True)
    except Exception:
        print("FAIL "+stage,flush=True);raise SystemExit(1) from None
if __name__=="__main__":main()
