"""Independent evidence and synthetic model round-trip; no real data or real model persistence."""
import argparse,json,hashlib,zipfile,os,tempfile
from pathlib import Path
import numpy as np
import joblib
from scripts.research_phase8 import FROZEN_CANDIDATES,matrix
from scripts.research_phase7 import model,CANDIDATES
from scripts import research_historical_robustness as h
PIN="0a24e3c8b111495d0842495e68852ffc45236e24864318fd367a0c00d90841f2"
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument("--zip",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.zip.stat().st_size>100000 or digest(a.zip)!=PIN:raise ValueError("Phase 7 digest")
    with zipfile.ZipFile(a.zip) as z:
        if z.namelist()!=["aggregate.json"] or z.getinfo("aggregate.json").file_size>2000000:raise ValueError("layout")
        v=json.loads(z.read("aggregate.json"))
    if v["schema"]!="wawp-phase7-exploratory-v1" or v["locked_atmospheric_pairs_accessed"]!=0:raise ValueError("schema")
    c=v["results"]["algorithm_comparison"]
    if {k:x["selected"] for k,x in c.items()}!=FROZEN_CANDIDATES:raise ValueError("candidate identity")
    # Never serialize real fitted models in this job. Synthetic parity only.
    rng=np.random.default_rng(814);X=rng.normal(size=(800,18));y=(X[:,0]+.4*X[:,1]>0).astype(int);test=X[:40].copy()
    parity={}
    with tempfile.TemporaryDirectory() as tmp:
        os.chmod(tmp,0o700)
        for k in CANDIDATES:
            m=model(k);m.fit(X,y);p=m.predict_proba(test)
            path=Path(tmp)/(k+".joblib");joblib.dump(m,path);path.chmod(0o600)
            # Only load file generated in this process, never an external pickle.
            q=joblib.load(path).predict_proba(test)
            parity[k]=float(np.max(np.abs(p-q)))
            if parity[k]>1e-12:raise ValueError("serialization mismatch")
    paths=("scripts/research_phase7.py","scripts/research_fixed_clock_prediction.py","scripts/research_historical_robustness.py","scripts/research_phase8.py","audit/local_weather_signatures/PHASE7A_PROSPECTIVE_CANDIDATE.md")
    out={"schema":"wawp-phase8-freeze-preparation-v1","status":"candidate_recipe_verified_not_frozen","phase7_zip_sha256":PIN,"candidate_identities":FROZEN_CANDIDATES,"source_hashes":{k:digest(k) for k in paths},"synthetic_roundtrip_max_abs_probability_difference":parity,"actual_models_serialized":False,"future_data_accessed":False,"prospective_active":False}
    a.out.mkdir(parents=True,exist_ok=True);(a.out/"freeze_preparation.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    lines=["# Phase 7 selection-period comparison — manuscript evidence","","2025 Jan-Sep training; Oct-Dec selection. No independent model comparison on future observations.","","| Horizon | Logistic | Spline GAM | LightGBM | XGBoost | Candidate |","|---|---:|---:|---:|---:|---|"]
    for key,x in c.items():
        lines.append("| "+key+" | "+" | ".join(f"{x['candidates'][k]['scores']['brier']:.8f}" for k in CANDIDATES)+" | "+x["selected"]+" |")
    lines.extend(["","All models share the same pressure and surface-state predictors. This does not establish incremental pressure value for tree learners; Phase 8 compares nested feature groups on identical rows. No prospective claim."])
    (a.out/"model_comparison_evidence.md").write_text("\n".join(lines)+"\n")
if __name__=="__main__":main()
