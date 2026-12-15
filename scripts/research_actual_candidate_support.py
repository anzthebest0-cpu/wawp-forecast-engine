"""Real archive support and temporary fit preparation, no prospective receipt claims.
No new providers, fitted model export, raw rows, or operational integration.
"""
import argparse,json,math,os
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from scripts.research_hour30_offline_validation import H,LOCAL,CORE,band,bias_from_eligible
from scripts.research_exact_cycle_rain_candidates import ENDS,WEIGHTS,supported,probability
from scripts.research_astra_joint_replay import correction
from src.retrospective_verification import load_runs,forecast_value,observation_at
from src.retrospective_calibration import pair_matrix
from src.retrospective_observations import read_extended_obs

ORIGIN=datetime(2026,12,1,tzinfo=timezone.utc)
CUT=ORIGIN-H

def temp_fit(runs,planned,obs):
    result={}
    for low,high in ((12,24),(25,48),(49,72),(73,96)):
        t=pair_matrix(runs,planned,obs,"temperature_2m",low,high)
        d=pair_matrix(runs,planned,obs,"dew_point_2m",low,high)
        td={(i,v):(y,x) for i,v,y,x in d}
        a=[];b=[]
        for i,v,y,x in t:
            if i>=ORIGIN or not CUT-30*24*H<v<=CUT:continue
            loc=v.astimezone(LOCAL);a.append((loc.date(),loc.hour,x[-1]-y))
            if (i,v) not in td:continue
            yy,xx=td[i,v]
            if yy>y or any(p>q for p,q in zip(xx,x)):continue
            b.append(dict(valid=v,T=x[-1],Td=xx[-1],obs_T=y,obs_Td=yy))
        fits=[bias_from_eligible(a,h) for h in range(24)]
        joint=[correction(b,h) for h in range(24)]
        result[f"{low}-{high}"]={"temperature_pairs":len(a),"temperature_dates":len({x[0] for x in a}),
            "temperature_hours_fit":sum(x is not None for x in fits),"temperature_local_hours_fit":sum(x is not None and x["hour_active"] for x in fits),
            "joint_pairs":len(b),"joint_dates":len({x["valid"].astimezone(LOCAL).date() for x in b}),
            "joint_hours_fit":sum(x is not None for x in joint),"joint_local_hours_fit":sum(x is not None and x["active_local_hour"] for x in joint)}
    return {"status":"historical_arithmetic_fit_preparation_only","origin_utc":ORIGIN.isoformat(),"bands":result,"receipt_verified":False}

def rain_fit(runs,planned,obs):
    rows=[];edge=ORIGIN-90*24*H
    for i in sorted({t for _,t in planned}):
        if i>=ORIGIN:continue
        p=[runs.get((m,i),(None,None))[1] for m in CORE]
        if any(x is None for x in p):continue
        for l in ENDS:
            v=i+l*H
            if v>CUT:continue
            y=[observation_at(obs,v-j*H,"precipitation") for j in range(6)]
            if None in y:continue
            arr=[[forecast_value(x,l-j,"precipitation") for j in range(6)] for x in p]
            if any(None in x for x in arr):continue
            a=np.array([sum(x) for x in arr])
            uk=p[CORE.index("UKMO_GLOBAL_10KM")]
            mo=[]
            for j in range(6):
                t=forecast_value(uk,l-j,"temperature_2m");d=forecast_value(uk,l-j,"dew_point_2m")
                # RH may not be present in the existing archive; do not invent it.
                r=uk.get("hourly",{}).get("relative_humidity_2m",[])
                if t is None or d is None or d>t+.5 or uk.get("hourly_units",{}).get("relative_humidity_2m")!="%" or l-j>=len(r):break
                rh=r[l-j]
                if type(rh) not in (float,int) or not math.isfinite(rh) or not 0<=rh<=100:break
                mo.append((max(0,t-d),rh))
            rows.append(dict(end=v,obs=sum(y),x=[float(WEIGHTS@(a>=1.)),float(np.log1p(WEIGHTS@a))],moisture=np.mean(mo,axis=0).tolist() if len(mo)==6 else None))
    def counts(z):
        wet={r["end"] for r in z if r["obs"]>=1.};dry={r["end"] for r in z if r["obs"]<1.}
        return {"pairs":len(z),"unique_ends":len(wet|dry),"wet_ends":len(wet),"dry_ends":len(dry),"wet_dates":len({v.astimezone(LOCAL).date() for v in wet}),"support_floor_met":supported(z)}
    older=[r for r in rows if r["end"]<edge];recent=[r for r in rows if r["end"]>=edge]
    om=[r for r in older if r["moisture"] is not None];rm=[r for r in recent if r["moisture"] is not None]
    wet={r["end"]:r["obs"] for r in rows if r["obs"]>=1.}
    # No fitted probabilities released; no fit if either segment fails the existing support floor.
    fits={}
    for name,o,r,mo in (("adaptive",older,recent,False),("matched_rainfall",om,rm,False),("moisture",om,rm,True)):
        fits[name]=bool(o and r and supported(o) and supported(r) and probability(o,r,r[-1],mo) is not None)
    return {"status":"provider_hourly_exact_cycle_historical_only","origin_utc":ORIGIN.isoformat(),"older":counts(older),"recent90":counts(recent),"moisture_older":counts(om),"moisture_recent90":counts(rm),
       "temporary_fit_completed":fits,"hurdle_wet_ends":len(wet),"hurdle_wet_dates":len({v.astimezone(LOCAL).date() for v in wet}),
       "native_interval_verified":False,"receipt_verified":False,"scope":"Provider-returned amounts, not verified native intervals; no score or fitted artifact"}

def nwp(w):
    obs,qc=read_extended_obs(w/"hourly",w/"checkpoint.db.zst")
    runs,planned,conflicts,verified=load_runs(w/"historical",min(obs),max(obs))
    result={"verified_bundles":verified,"planned_identities":len(planned),"accepted_identities":len(runs),"conflicts":len(conflicts),"obs_hours":len(obs)}
    with ThreadPoolExecutor(max_workers=2) as pool:
        fs={"temperature":pool.submit(temp_fit,runs,planned,obs),"rainfall":pool.submit(rain_fit,runs,planned,obs)}
        for k,f in fs.items():
            try:result[k]=f.result()
            except Exception as e:result[k]={"status":"blocked","error_type":type(e).__name__}
    return result

def local(w):
    from scripts.research_astra_lagged import collect_from_approved_archives
    from scripts import research_historical_robustness as h
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import LogisticRegression
    pairs,qc=collect_from_approved_archives(w/"minute",w/"empty",w/"checkpoint.db.zst")
    train=[b for _,b in pairs["direct_hourly_60"] if b["stage"]=="train"]
    y=h.labels(train,.5)
    out={"training_rows":len(train),"wet_hours":int(y.sum()),"wet_dates":len({r["day"] for r,v in zip(train,y) if v}),"source_counts":dict(Counter(r["source"] for r in train)),"support_floor_met":bool(h.trainable(train,y)),"temporary_fits":{},"receipt_verified":False}
    if out["support_floor_met"]:
        for k in ("state","pressure_raw"):
            x=h.X(train,k);m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=h.SEED))
            m.fit(x,y);out["temporary_fits"][k]={"fit_completed":True,"feature_count":x.shape[1],"converged":bool(m[-1].n_iter_[0]<1000)}
    out["status"]="historical_training_only";return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    flags=json.loads((a.work/"transfer_status.json").read_text())
    result={"status":"historical_candidate_preparation_not_frozen","transfers":flags,"tracks":{},"no_live_activation":True}
    jobs={}
    with ThreadPoolExecutor(max_workers=2) as pool:
        if flags.get("nwp")=="ready":jobs["nwp"]=pool.submit(nwp,a.work)
        if flags.get("local")=="ready":jobs["local"]=pool.submit(local,a.work)
        for k in ("nwp","local"):
            if k not in jobs:result["tracks"][k]={"status":"blocked_by_input_transfer"};continue
            try:result["tracks"][k]=jobs[k].result()
            except Exception as e:result["tracks"][k]={"status":"blocked","error_type":type(e).__name__}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open("x") as f:json.dump(result,f,indent=2,allow_nan=False)
    print("Candidate support",json.dumps(result,allow_nan=False))
if __name__=="__main__":main()
