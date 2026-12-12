"""Aggregate-only planning sensitivity. Not an empirical prospective power estimate."""
import json,math,random,sys
from pathlib import Path
from scripts.research_astra_evidence import load
def scenario(effect,sd,blocks,coverage,rho,seed=20261213,reps=5000):
    # Normal block-mean scenario, independent Bernoulli missing blocks; known
    # variance inflation for illustrative AR(1). No event/season support guarantee.
    rng=random.Random(seed);passed=null=usable=0
    design=(1+rho)/(1-rho)
    for _ in range(reps):
        n=sum(rng.random()<coverage for i in range(blocks))
        if n<8:continue
        usable+=1;se=sd*math.sqrt(design/n);noise=rng.gauss(0,se)
        passed+=effect+noise>1.96*se;null+=noise>1.96*se
    return dict(usable_fraction=usable/reps,positive_lower_bound_fraction=passed/reps,null_positive_fraction=null/reps)
def main():
    root,out=map(Path,sys.argv[1:]);a=load(root,"a6b");b=load(root,"a8")
    if any(x["locked_atmospheric_pairs_accessed"]!=0 for x in (a,b)):raise ValueError("scope")
    items=[]
    x=a["results"]["pressure"]["60"]["0.5"]["overall"]["models"]
    items.append(("logistic60_reused2026",14,x["state"],x["pressure_raw"],"nominal_14d_brier_gain_ci"))
    for name,k in (("lightgbm","60"),("xgboost","direct_hourly_60")):
        x=b["results"][name][k]["relative_to_state"]["models"]
        items.append((name+"_"+k+"_selection2025",7,x["state"],x["pressure"],"nominal_7d_brier_gain_ci"))
    result={}
    for name,width,base,p,ci_key in items:
        q=p[ci_key];lo,hi=q["brier_gain"];sd=(hi-lo)/3.92*math.sqrt(q["blocks"]);effect=base["brier"]-p["brier"]
        z={"historical_absolute_gain":effect,"block_width_days":width,"sd_proxy":sd,"historical_blocks":q["blocks"],"scenarios":[]}
        for days in (182,365,548,730):
            blocks=days//width
            for cov,rho in ((1.,0.),(.8,0.),(.8,.3)):
                n=blocks*cov
                z["scenarios"].append(dict(days=days,coverage=cov,rho=rho,nominal_mde80=2.8*sd*math.sqrt((1+rho)/(1-rho)/n),**scenario(effect,sd,blocks,cov,rho)))
        result[name]=z
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(schema="wawp-aggregate-power-sensitivity-v1",status="illustration_not_empirical_power",limitations=["Normal block means and proxy SD inferred from 300-draw development intervals","Unknown dependence, rare events, selection bias and seasonal missingness","No actual lag-adjusted loss vectors; no study duration or effect threshold locked"],results=result),indent=2)+"\n")
if __name__=="__main__":main()
