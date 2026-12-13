"""Reproducibility manifest, not a signed freeze or independent custody."""
import hashlib,json,platform,subprocess,sys
from pathlib import Path
from importlib.metadata import version
def main(out):
    paths=["requirements.txt","requirements-preview-constraints.txt","src/retrospective_calibration.py","scripts/research_nwp_validation_ledger.py","scripts/research_nwp_secondary_ledger.py","scripts/research_nwp_secondary_pilot.py","scripts/research_nwp_variable_calibration.py","scripts/research_nwp_followup.py","scripts/research_nwp_refinement.py","scripts/research_astra_robust_joint.py","audit/local_weather_signatures/NWP_PROSPECTIVE_PROTOCOL_DRAFT.json"]
    info=dict(status="reproducibility_inventory_not_signed_freeze",commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),python=platform.python_version(),platform=platform.platform(),packages={k:version(k) for k in ("numpy","scikit-learn","scipy")},installed_packages=subprocess.check_output([sys.executable,"-m","pip","freeze"],text=True).splitlines(),sha256={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths},gates={"external_witness":"not_configured","independent_label_custodian":"not_confirmed","institutional_approval":"not_verified","dependency_lock":"inventory_only","live_activation":"disabled"})
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(info,indent=2)+"\n")
if __name__=="__main__":main(Path(sys.argv[1]))
