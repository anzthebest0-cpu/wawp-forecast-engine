"""Time-bounded R2-only regional trial. No deletion, Drive access or forecast writes."""
import argparse,json,os,re,tempfile
from datetime import datetime,timezone
from pathlib import Path
from titan_private_numeric_archive import api,source_artifacts,valid_source,SEEDS,need,dump,load
from titan_archive_queue import plan
from titan_numeric_r2 import R2Archive,key
from titan_r2_pilot import archive,restore

CAP=4_000_000_000
END=datetime(2026,12,14,7,tzinfo=timezone.utc)
MAX_BATCH=8
def now():return datetime.now(timezone.utc)
def output(name,value):
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write(name+"="+str(value)+"\n")
def archive_batch(r2):
    start=now()
    a=r2.inventory()
    verified={}
    for k in a:
        m=re.fullmatch(r"spatial-numerical-v1/verified-([0-9]+)\.json",k)
        if m:
            name=f"generation-{m.group(1)}.json"
            need(key(name) in a,"Verified receipt without generation")
            verified[name]=True
    q=plan(api,source_artifacts,valid_source,verified,SEEDS,now=start) if start<END else {"recoverable":[],"source_gaps":[],"no_baseline_or_deleted":[]}
    selected=q["recoverable"][:MAX_BATCH]
    q.update({"trial_end_utc":END.isoformat(),"trial_closed":start>=END,"bucket_bytes_before":sum(a.values()),"cap_bytes":CAP,"verified_receipts":len(verified),"selected":selected})
    Path("titan-r2-trial-queue.json").write_bytes(dump(q))
    print("TITAN_R2_TRIAL_QUEUE",json.dumps(q),flush=True)
    reports=[]
    for item in selected:
        if now()>=END:break
        with tempfile.TemporaryDirectory() as td:
            reports.append(archive(item["run"],Path(td),r2))
        Path("titan-r2-trial-archive.json").write_bytes(dump(reports))
    Path("titan-r2-trial-archive.json").write_bytes(dump(reports))
    output("batch",json.dumps([{"run":r["source_run"],"sha":r["marker_sha256"],"bytes":r["marker_bytes"]} for r in reports],separators=(",",":")))
    output("gaps",len(q["source_gaps"]))
    output("count",len(reports))
    print("TITAN_R2_TRIAL_ARCHIVE",json.dumps({"generations":len(reports),"bucket_bytes":sum(r2.inventory().values()),"trial_closed":now()>=END,"api_operations":r2.calls}),flush=True)
def restore_batch(r2,batch):
    need(isinstance(batch,list) and len(batch)<=MAX_BATCH and len({x["run"] for x in batch})==len(batch),"Invalid batch")
    results=[]
    for item in batch:
        run=item["run"]
        need(type(run) is int and run>0 and re.fullmatch(r"[0-9a-f]{64}",item["sha"]) and type(item["bytes"]) is int,"Invalid restore target")
        with tempfile.TemporaryDirectory() as td:
            w=Path(td)
            report=restore(run,w,r2,item["sha"],item["bytes"])
            # Stable proof receipt written only after independent numerical restore.
            p=w/f"verified-{run}.json"
            p.write_bytes(dump({"schema":"titan-r2-restore-proof-v1","source_run":run,"marker_sha256":item["sha"],"catalog_sha256":report["catalog_sha256"],"native_leads":81,"models":5}))
            r2.put_verified(p,w/"proof-readback.json")
            results.append(report)
            Path("titan-r2-trial-restore.json").write_bytes(dump(results))
    Path("titan-r2-trial-restore.json").write_bytes(dump(results))
    a=r2.inventory()
    print("TITAN_R2_TRIAL_RESTORE",json.dumps({"generations":len(results),"bucket_bytes":sum(a.values()),"objects":len(a),"api_operations":r2.calls,"deletions":0}),flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["archive","restore"]);args=p.parse_args()
    r2=R2Archive(cap=CAP)
    if args.mode=="archive":archive_batch(r2)
    else:restore_batch(r2,json.loads(os.environ["RESTORE_BATCH"]))
if __name__=="__main__":main()
