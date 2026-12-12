"""Reproduce manuscript table from pinned aggregate-only artifacts."""
import argparse,hashlib,json,zipfile
from pathlib import Path
PINS={"6b":("b53acfc4e1d2bf3d8bd28c433aa041156b6d9f52ab1bb83bc87c6eed27f1e6aa","wawp-phase6b-exploratory-v1"),"6c":("fdae30af5b1580b6155bdd58564cfe020976c2e1ed78e49dbf40e94b4490a1b2","wawp-phase6c-exploratory-v1")}
def load(p,key):
    digest,schema=PINS[key]
    if p.stat().st_size>100000 or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError("artifact digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=["aggregate.json"] or z.getinfo("aggregate.json").file_size>2000000:raise ValueError("artifact layout")
        v=json.loads(z.read("aggregate.json"))
    if v["schema"]!=schema or v["locked_atmospheric_pairs_accessed"]!=0:raise ValueError("artifact schema")
    return v
def generate(a,b):
    lines=["# Manuscript evidence table — exploratory retrospective only","","Both source archive SHA-256 digests verified; no raw observations. 2026 repeatedly examined. No independent gauge or prospective validation.","","| Horizon | Raw pressure Brier gain (%) | Dry-antecedent refit gain (%) | Pressure intercept recalibration gain (%) |","|---|---:|---:|---:|"]
    for k in ("15","30","60","direct_hourly_60"):
        def get(v):return float(v["relative_brier_gain_pct"])
        p=get(a["results"]["pressure"][k]["0.5"]["overall"]["models"]["pressure_raw"])
        d=get(b["results"]["dry_antecedent"][k]["models"]["pressure_raw"])
        c=get(b["results"]["intercept_recalibration"][k]["calibration_only"]["pressure_raw"]["models"]["recalibrated"])
        lines.append(f"| {k} | {p:.3f} | {d:.3f} | {c:.3f} |")
    lines.extend(["","Comparators differ: original surface-state baseline, dry-refit surface-state baseline, and each pressure model's own uncalibrated prediction, respectively. These are not interchangeable.","","## Manuscript outline","1. Site, instruments, provenance, relocation uncertainty.","2. Causal features, rainfall reconstruction and direct hourly sensitivity.","3. Chronological splits, common cases and paired uncertainty.","4. Pressure, calibration, wind and interaction results including negative findings.","5. Limitations: selection reuse, same-system rainfall labels, missingness and sampling, no physical causation.","6. Prospective study as a separate registered investigation."])
    return "\n".join(lines)+"\n"
def main():
    p=argparse.ArgumentParser()
    for k in ("b","c","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(generate(load(a.b,"6b"),load(a.c,"6c")))
if __name__=="__main__":main()
