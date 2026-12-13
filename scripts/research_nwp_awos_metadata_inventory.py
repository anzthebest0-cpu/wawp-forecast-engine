"""Inventory only approved existing AWOS archive paths; never download a file."""
import json,os,re,subprocess,sys
from pathlib import Path
def run(w,out):
    if os.environ.get("GITHUB_EVENT_NAME")!="push" or os.environ.get("GITHUB_RUN_ATTEMPT")!="1" or os.environ.get("GITHUB_REF")!="refs/heads/codex/local-weather-signature-research" or os.environ.get("GITHUB_WORKFLOW")!="WAWP GFS and AWOS Readiness Diagnostics":raise ValueError("execution gate")
    w.mkdir(mode=0o700,parents=True,exist_ok=True);c=w/"rclone.conf"
    config=os.environ.pop("WAWP_RCLONE_CONFIG","")
    root=os.environ.pop("WAWP_ARCHIVE_FOLDER_ID","")
    if not config or not root:raise ValueError("missing archive configuration")
    c.write_text(config);c.chmod(0o600);os.environ["RCLONE_CONFIG"]=str(c);os.environ["RCLONE_CONFIG_WAWP_ROOT_FOLDER_ID"]=root
    def cmd(args):
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=60);return json.loads(p.stdout)
    try:
        d=cmd(["rclone","lsjson","wawp:awos-inbox","--files-only","--no-modtime"])
        r=cmd(["gh","release","view","awos-inbox","--repo",os.environ["GITHUB_REPOSITORY"],"--json","assets"])["assets"]
        def collect(rows,name,size):
            z={}
            for x in rows:
                m=re.fullmatch(r"000HLY\.(\d{6})\.dat",x[name])
                if m and "202101"<=m[1]<="202612":
                    z.setdefault(m[1],[]).append(x[size])
            return z
        a,b=collect(d,"Name","Size"),collect(r,"name","size")
        result=dict(status="metadata_only",months={k:{"drive_count":len(a.get(k,[])),"release_count":len(b.get(k,[])),"drive_bytes":sum(a.get(k,[])),"release_bytes":sum(b.get(k,[]))} for k in sorted(set(a)|set(b))},december_original_present="202612" in a or "202612" in b,pre_april_2026_original_present=any(k<"202604" for k in set(a)|set(b)),file_contents_retrieved=0,limits=["No row freshness or observation coverage can be inferred from file size","Only known inbox and release; no station computer or backup search","No custodian approval inferred"])
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+"\n")
    finally:c.unlink(missing_ok=True)
if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]))
