"""Local-only runner for the same focused historical experiments.

No remote acquisition, credentials, workflow dispatch, model export or production changes.
Run only on an authorized private machine with existing archives.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

from scripts.research_focused_science_recovery import (
    station_plan, nwp_plan, CHECKPOINT_SHA, digest,
)

def inventory(folder, source):
    if not folder.is_dir():
        raise ValueError("missing archive directory")
    name,size=("Name","Size") if source=="drive" else ("name","size")
    return [{name:p.name,size:p.stat().st_size}
            for p in folder.iterdir() if p.is_file() and not p.is_symlink()]

def plan(root, track):
    d,r=station_plan(inventory(root/"drive","drive"),
                     inventory(root/"release","release") if track=="lag" else [],track)
    n=nwp_plan(inventory(root/"historical","drive")) if track=="joint" else []
    cp=root/"checkpoint.db.zst"
    if not cp.is_file() or cp.is_symlink() or not 0<cp.stat().st_size<=250_000_000:
        raise ValueError("missing or invalid checkpoint")
    if digest(cp,"sha256")!=CHECKPOINT_SHA:
        raise ValueError("checkpoint identity mismatch")
    if shutil.which("zstd") is None:
        raise ValueError("zstd not installed")
    return d,r,n,cp

def stage(source,dest,rows,key,size):
    dest.mkdir(mode=0o700)
    for row in rows:
        p=source/row[key]
        if p.is_symlink() or not p.is_file() or p.stat().st_size!=row[size]:
            raise ValueError("local inventory changed")
        (dest/p.name).symlink_to(p.resolve())

def run(root,track,out,check):
    d,r,n,cp=plan(root,track)
    print(json.dumps({"track":track,"status":"inventory_ready","drive_files":len(d),
        "release_files":len(r),"nwp_bundles":len(n),"checkpoint_sha256_verified":True,
        "note":"Local counts and pinned checkpoint only; bundle/observation validation runs during analysis."}),flush=True)
    if check:return
    if out is None or out.exists():raise ValueError("new output path required")
    from scripts.research_hour30_rainfall_focused import rainfall,temperature
    with tempfile.TemporaryDirectory(prefix="wawp-local-research-") as tmp:
        w=Path(tmp)
        stage(root/"drive",w/"drive",d,"Name","Size")
        stage(root/"release",w/"release",r,"name","size")
        stage(root/"historical",w/"historical",n,"Name","Size")
        (w/"checkpoint.db.zst").symlink_to(cp.resolve())
        result=(rainfall if track=="lag" else temperature)(w)
    result["execution"]="local_existing_archives"
    result["prospective_validation"]=False
    # Aggregate results only. Never upload automatically; review locally first.
    serialized=json.dumps(result,indent=2,allow_nan=False)
    fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:f.write(serialized+"\n")
    print("Aggregate analysis completed.",flush=True)

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--track",choices=("lag","joint"),required=True)
    p.add_argument("--check",action="store_true")
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    try:run(a.archive.resolve(),a.track,a.out,a.check)
    except Exception as e:
        print("Local research blocked or failed:",type(e).__name__,flush=True)
        raise SystemExit(1) from None

if __name__=="__main__":main()
