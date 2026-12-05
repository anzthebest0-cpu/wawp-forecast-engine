"""Compare native lossless renders against a verified prior real-cycle catalogue.

One median-byte panel per model/product/domain stratum provides a weighted
estimate of the full generation. The actual publication inventory is checked
independently; an estimate never authorizes deployment.
"""
import hashlib
import json
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

from pilot_full_spatial_render import render, SPATIAL_DPI, MODELS, SPECS, DOMAINS

def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    source=Path("benchmark-reference");receipt=json.loads((Path("benchmark-receipt")/"rolling-baseline.json").read_text())
    catalog=source/"catalog.json"
    assert digest(catalog)==receipt["catalog_sha256"]
    c=json.loads(catalog.read_text());assert c["report"]["passed"] and c["report"]["sources"]==receipt["sources"]
    entries=[e for g in c["comparisons"] for e in g["panels"]]
    assert len(entries)==receipt["panels"]==len({e["id"] for e in entries})
    assert {e["product"] for e in entries}==set(SPECS)
    strata=defaultdict(list)
    for e in entries:strata[(e["model"],e["product"],e["domain"])].append(e)
    manifests={}
    for m in MODELS:
        path=Path("benchmark-cache")/f"titan-full-cache-{m}"
        manifest=path/"manifest.json"
        assert digest(manifest)==receipt["sources"][m]["manifest_sha256"]
        data=json.loads(manifest.read_text());assert data["passed"] and data["cycle"]==receipt["sources"][m]["cycle"]
        manifests[m]=(path,{e["lead"]:e for e in data["entries"]})
    out=Path("spatial-size-benchmark");out.mkdir();stats=[];preview=set()
    with tempfile.TemporaryDirectory() as temp:
        temp=Path(temp)
        for (m,p,d),rows in sorted(strata.items()):
            rows=sorted(rows,key=lambda e:(e["bytes"],e["id"]))
            ref=rows[len(rows)//2];folder,manifest=manifests[m];e=manifest[ref["lead"]]
            path=folder/e["file"]
            assert e["sha256"]==ref["numeric_sha256"]==digest(path)
            assert e["valid_utc"]==ref["valid_utc"] and list(e["windows"].get(p,[]))==ref["window_utc"] and p in e["products"]
            image=source/ref["path"];assert image.stat().st_size==ref["bytes"] and digest(image)==ref["sha256"]
            result=render(temp,p,ref["valid_utc"],tuple(ref["window_utc"]),[(m,ref["init_utc"],e,path)],d)
            baseline=sum(x["bytes"] for x in rows);estimate=round(baseline*result["bytes"]/ref["bytes"])
            stats.append({"model":m,"product":p,"domain":d,"count":len(rows),"sample_old_bytes":ref["bytes"],"sample_new_bytes":result["bytes"],"baseline_bytes":baseline,"estimated_bytes":estimate})
            if p in ("rain","rh850","wind925","PMSL","mfc925","cape") and d=="kolaka" and p not in preview:
                shutil.copyfile(temp/result["file"],out/f"{p}-{m}-new.webp")
                shutil.copyfile(image,out/f"{p}-{m}-old.webp");preview.add(p)
            (temp/result["file"]).unlink()
    old=sum(x["baseline_bytes"] for x in stats);estimated=sum(x["estimated_bytes"] for x in stats)
    report={"source_run":receipt["run"],"dpi":SPATIAL_DPI,"panels":len(entries),"sample_count":len(stats),"baseline_image_bytes":old,"projected_image_bytes":estimated,"catalogue_bytes":catalog.stat().st_size,"projected_inventory_bytes":estimated+catalog.stat().st_size,"projected_reduction_pct":round((1-estimated/old)*100,2),"strata":stats}
    (out/"report.json").write_text(json.dumps(report,indent=2));print("SPATIAL_SIZE_BENCHMARK",json.dumps({k:v for k,v in report.items() if k!="strata"}),flush=True)
    assert report["projected_inventory_bytes"]<300_000_000,"Projected inventory misses 300 MB working target"

if __name__=="__main__":main()
