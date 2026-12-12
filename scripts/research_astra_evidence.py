"""Aggregate-only evidence, no live provider/observation calls."""
import json,hashlib,zipfile,sys
from pathlib import Path
PINS={"b1":("edba50ae77503c50c5215f804ffce6fd44eade95cb29acef1f116ac054222eb6","status.json"),"b2":("1d2c888d4919798600cc0e5c9a1f33d604bf6503e7ecc02873fa666750d48aa3","status.json"),"a8":("591e86828fafab0ca034b8bbe83c1321bd4c066ea501a74187e5225b1a4e1e7c","aggregate.json"),"a6b":("b53acfc4e1d2bf3d8bd28c433aa041156b6d9f52ab1bb83bc87c6eed27f1e6aa","aggregate.json"),"a6c":("fdae30af5b1580b6155bdd58564cfe020976c2e1ed78e49dbf40e94b4490a1b2","aggregate.json")}
def load(root,key):
    p=root/(key+".zip");sha,name=PINS[key]
    if p.stat().st_size>1000000 or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError("digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=[name] or z.getinfo(name).file_size>2000000:raise ValueError("layout")
        return json.loads(z.read(name))
def main():
    root,out=map(Path,sys.argv[1:]);out.mkdir(parents=True,exist_ok=True)
    a={k:load(root,k) for k in PINS}
    b=[]
    for key in ("b1","b2"):
        x=a[key];s=x["source_acquisition"];m=x["matching"]
        if m["total"]!=m["elapsed"]+m["future_valid"] or m["elapsed"]!=sum(m[k] for k in ("matched","awaiting_awos","before_awos_archive","missing_awos_hour","invalid_or_unavailable_observation","no_awos_archive")):raise ValueError("coverage partition")
        b.append(dict(core_accepted=s["core_accepted"],core_expected=s["core_expected"],missing_core=s["missing_core"],missing_status={k:s["final_status_by_model"][k] for k in s["missing_core"]},retried=s["retried_models"],recovered=s["recovered_models"],raw_rows=x["raw_rows"],candidate_rows=x["candidate_rows"],fresh=x["awos_freshness_gate_passed"],matching=m,verified_fraction=m["matched"]/m["elapsed"]))
    (out/"nwp_coverage_diagnosis.json").write_text(json.dumps(dict(status="two_snapshot_diagnosis_not_full_cycle_census",snapshots=b,root_cause_not_verified=True),indent=2)+"\n")
    for key in ("a8","a6b","a6c"):
        if a[key]["locked_atmospheric_pairs_accessed"]!=0:raise ValueError("scope")
    lines=["# Historical local pressure manuscript — evidence correction","Development evidence, not independent validation. No private fits reconstructed.","","| Algorithm | 15 min | 30 min | 60 min | Direct hourly |","|---|---:|---:|---:|---:|"]
    for alg,v in a["a8"]["results"].items():
        lines.append("| "+alg+" | "+" | ".join(f"{v[k]['relative_to_state']['models']['pressure']['relative_brier_gain_pct']:.3f}%" for k in ("15","30","60","direct_hourly_60"))+" |")
    p=a["a8"]["results"]["lightgbm"]["60"]["relative_to_state"]["models"]["pressure"];lines.extend(["",f"60-min LightGBM absolute paired Brier interval: {p['nominal_7d_brier_gain_ci']['brier_gain']}. This crosses zero.", "Paper 1 primary: conditional incremental pressure information, not learner superiority or cold-pool detection. Include dry climatology, dry/wet contributions, original-label sensitivity, QC attrition and tide controls. Phase 6B/C archive identities also checked; no new private processing. Manuscript remains subject to measurement documentation and disclosure approval."])
    (out/"manuscript_evidence_correction.md").write_text("\n".join(lines)+"\n")
if __name__=="__main__":main()
