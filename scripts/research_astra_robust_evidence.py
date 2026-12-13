"""Verify previous aggregate bytes and produce compact correction, no private inputs."""
import sys,zipfile,hashlib,json
from pathlib import Path
def load(p,sha):
    if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError("digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=["aggregate.json"]:raise ValueError("layout")
        return json.loads(z.read("aggregate.json"))
def main():
    a,b,out=map(Path,sys.argv[1:]);x=load(a,"4600834fefde94a3bc09e285f5ade900ab0968ffca0442a3621817580121dc71");y=load(b,"03cabec6a703f8ebe6409170a3d50c9edf6cd049a8f173e11a9e4ce0e881306e")
    lines=["# Verified historical result correction","Artifacts 16647200711 and 16647085707; exploratory, not independent.","","| Target | Lag | State BS | Pressure BS | Gain % | 14d interval |","|---|---|---:|---:|---:|---|"]
    for k,v in x["results"].items():
        for lag,s in v["results"].items():
            m=s["models"];p=m["pressure_raw"]
            lines.append(f"| {k} | {lag} | {m['state']['brier']:.6f} | {p['brier']:.6f} | {p['relative_brier_gain_pct']:.3f} | {s['pressure_14d_gain_ci']} |")
    lines.extend(["","| Group | Candidate | T MAE | Td MAE | Derived RH MAE | Violations |","|---|---|---:|---:|---:|---:|"])
    for k in ("all","wet_observed_ge1_5"):
        v=y[k]
        for n,s in v["scores"].items():lines.append(f"| {k} | {n} | {s['T_mae']:.3f} | {s['Td_mae']:.3f} | {s['derived_RH_mae_pp']} | {s['Td_above_T']} |")
    lines.append("Wet support: 191 pairs, 29 unique hours, 17 dates. No direct cap/log interval in prior aggregate. RH derived from T/Td. Pressure 14d intervals unavailable, not zero-crossing.")
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text("\n".join(lines)+"\n")
if __name__=="__main__":main()
