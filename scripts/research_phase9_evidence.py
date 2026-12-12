"""Phase 9 manuscript bridge using only pinned released aggregates."""
import argparse,hashlib,json,zipfile
from pathlib import Path
PINS={"7":("0a24e3c8b111495d0842495e68852ffc45236e24864318fd367a0c00d90841f2","wawp-phase7-exploratory-v1"),"8":("591e86828fafab0ca034b8bbe83c1321bd4c066ea501a74187e5225b1a4e1e7c","wawp-phase8-exploratory-v1")}
def load(p,key):
    pin,schema=PINS[key]
    if p.stat().st_size>100000 or hashlib.sha256(p.read_bytes()).hexdigest()!=pin:raise ValueError("digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=["aggregate.json"] or z.getinfo("aggregate.json").file_size>2000000:raise ValueError("layout")
        a=json.loads(z.read("aggregate.json"))
    if a["schema"]!=schema or a["locked_atmospheric_pairs_accessed"]!=0:raise ValueError("schema")
    return a
def main():
    p=argparse.ArgumentParser();p.add_argument("--seven",type=Path,required=True);p.add_argument("--eight",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    s=load(a.seven,"7");e=load(a.eight,"8")
    lines=["# Scientific evidence — Phase 9 manuscript bridge","","Selection-period results only. No independent prospective validation.","","| Horizon | Algorithm | Pressure-model Brier | State-model Brier | Incremental pressure gain (%) |","|---|---|---:|---:|---:|"]
    for k,v in s["results"]["algorithm_comparison"].items():
        algorithm=v["selected"];z=e["results"][algorithm][k]["relative_to_state"]["models"]
        lines.append(f"| {k} | {algorithm} | {z['pressure']['brier']:.8f} | {z['state']['brier']:.8f} | {z['pressure']['relative_brier_gain_pct']:.3f} |")
    lines.extend(["","Both archive digests validated. Phase 7 compares algorithms with common pressure features; Phase 8 compares features within algorithms. These are distinct questions. Same-system rainfall verification, reused historical selection, short seasonal coverage, complete-case restriction and dependence limit claims. A physical cause cannot be established by ablation.","","Prospective research: preserve pressure-enhanced and pressure-free candidates alongside fixed logistic and climatology comparators. No prospective data or fitted model export in this job."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text("\n".join(lines)+"\n")
if __name__=="__main__":main()
