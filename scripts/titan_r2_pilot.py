"""Recover one approved regional generation into R2; restore in separate job."""
import argparse,json,os,re,tempfile
from pathlib import Path
from titan_private_numeric_archive import api,gh,valid_source,source_artifacts,MODELS,need,sha,dump,load
from titan_numeric_restore import make_pack,checked_pack
from titan_numeric_r2 import R2Archive,key,CAP,MAX_OBJECT

def archive(run,w,r2):
    source=api(f"actions/runs/{run}");need(valid_source(source,run),"Unapproved source run")
    arts=source_artifacts(run)
    def download(name,dest):
        need(name in arts and not arts[name]["expired"] and arts[name]["size_in_bytes"]>0,"Source artifact unavailable")
        gh("run","download",run,"--name",name,"--dir",dest)
    download("titan-rolling-baseline",w/"receipt")
    download("titan-auto-publication-report",w/"proof")
    receipt=load(w/"receipt/rolling-baseline.json");proof=load(w/"proof/automated-publication-report.json")
    need(receipt["run"]==run and receipt["revision"]==source["head_sha"] and receipt["advanced"] is True and set(receipt["sources"])==set(MODELS) and proof["passed"] is True and proof["advanced"] is True and proof["archived_replay"] is False and proof["candidate_catalog_sha256"]==receipt["catalog_sha256"],"Invalid source proof")
    packs={};refs={}
    for model in MODELS:
        folder=w/model;download("titan-full-cache-"+model,folder)
        p,ref=make_pack(folder,model,receipt["sources"][model],w)
        packs[model]=p;refs[model]={**ref,"key":key(p.name)}
    marker={"schema":"titan-r2-regional-v1","source_run":run,"source_revision":source["head_sha"],"catalog_sha256":receipt["catalog_sha256"],"models":refs,"native_leads":sum(v["entries"] for v in refs.values())}
    need(marker["native_leads"]==81,"Incomplete regional generation")
    mp=w/f"generation-{run}.json";mp.write_bytes(dump(marker))
    before,added=r2.ensure_capacity([*packs.values(),mp])
    back=w/"readback";back.mkdir()
    reused=0
    for model,p in packs.items():
        result=r2.put_verified(p,back/p.name)
        reused+=int(result["reused"])
        print("TITAN_R2_PACK_PASS",json.dumps({"model":model,"bytes":result["bytes"],"reused":result["reused"]}),flush=True)
    result=r2.put_verified(mp,back/mp.name)
    marker_sha=result["sha256"]
    # Prove create-only semantics on identical existing bytes, not destructive test data.
    second=w/"conditional";second.mkdir()
    need(r2.put_verified(mp,second/mp.name)["reused"],"R2 did not reject conditional write")
    report={"passed":True,"source_run":run,"catalog_sha256":receipt["catalog_sha256"],"marker_sha256":marker_sha,"marker_bytes":mp.stat().st_size,"models":len(refs),"native_leads":81,"pack_bytes":sum(x["bytes"] for x in refs.values()),"bucket_bytes_before":before,"planned_new_bytes":added,"bucket_bytes_after":sum(r2.inventory().values()),"cap_bytes":r2.cap,"reused_packs":reused,"conditional_write_rejected":True,"api_operations":r2.calls,"deletions":0}
    print("TITAN_R2_ARCHIVE_PASS",json.dumps(report),flush=True)
    return report

def restore(run,w,r2,expected,size):
    # Fresh runner, no GitHub source downloads or local upload cache.
    marker=w/f"generation-{run}.json";r2.read(marker.name,marker,size,expected)
    g=load(marker)
    need(g["schema"]=="titan-r2-regional-v1" and g["source_run"]==run and g["native_leads"]==81 and set(g["models"])==set(MODELS),"Unexpected committed generation")
    total=0;size=0;cache=w/"restored";cache.mkdir()
    for model in MODELS:
        ref=g["models"][model];name=ref["name"]
        need(name=="model-"+model+"-"+ref["manifest_sha256"]+".zip" and ref["key"]==key(name),"Object key differs")
        p=w/name;r2.read(name,p,ref["bytes"],ref["sha256"])
        total+=checked_pack(p,ref,model,cache/model);size+=ref["bytes"]
        print("TITAN_R2_RESTORE_MODEL_PASS",json.dumps({"model":model,"leads":ref["entries"],"bytes":ref["bytes"]}),flush=True)
    need(total==81,"Incomplete restoration")
    report={"passed":True,"source_run":run,"catalog_sha256":g["catalog_sha256"],"marker_sha256":expected,"models":5,"native_leads":total,"bytes":size,"api_operations":r2.calls,"remote_readback":True,"chart_regeneration":False}
    print("TITAN_R2_RESTORE_PASS",json.dumps(report),flush=True);return report

def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["archive","restore"]);p.add_argument("run",type=int);p.add_argument("--marker-sha",default="");p.add_argument("--marker-bytes",type=int,default=0);a=p.parse_args()
    with tempfile.TemporaryDirectory() as td:
        r2=R2Archive();w=Path(td)
        report=archive(a.run,w,r2) if a.mode=="archive" else restore(a.run,w,r2,a.marker_sha,a.marker_bytes)
    Path("titan-r2-"+a.mode+"-report.json").write_bytes(dump(report))
    if a.mode=="archive" and os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write(f"marker_sha={report['marker_sha256']}\nmarker_bytes={report['marker_bytes']}\n")
if __name__=="__main__":main()
