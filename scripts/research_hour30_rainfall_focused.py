"""Two bounded development checks; not a prospective replay or causal attribution."""
from collections import defaultdict,Counter
from datetime import datetime,timedelta,timezone
import math
import numpy as np
from scripts import research_hour30_offline_validation as kernel
from scripts.research_astra_joint_replay import rows_from_approved_archives,correction,predict,local_hour,local_day,utc,paired_interval
from scripts.research_astra_lagged import collect_from_approved_archives
from scripts import research_historical_robustness as h

def temperature(w):
    rows=rows_from_approved_archives(w/"historical",w/"drive",w/"checkpoint.db.zst")
    groups=defaultdict(list)
    for r in rows:groups[r["band"]].append(dict(r,init=utc(r["init"]),valid=utc(r["valid"])))
    n=0;err0=err1=0.;maxdiff=0.;active=0;dates=set();hours=set()
    for k,group in groups.items():
        cycles=defaultdict(list)
        for r in group:cycles[r["init"]].append(r)
        for init,current in sorted(cycles.items()):
            if init<datetime(2026,5,15,tzinfo=timezone.utc):continue
            cut=init-timedelta(hours=1)
            past=[r for r in group if r["init"]<init and cut-timedelta(days=30)<r["valid"]<=cut]
            eligible=[(local_day(r["valid"]),local_hour(r["valid"]),r["T"]-r["obs_T"]) for r in past]
            for hour in set(local_hour(r["valid"]) for r in current):
                ref=correction(past,hour); got=kernel.bias_from_eligible(eligible,hour)
                if (ref is None)!=(got is None):raise ValueError("fit_support_mismatch")
                if ref is None:continue
                if ref["active_local_hour"]!=got["hour_active"]:raise ValueError("fallback_mismatch")
                for r in current:
                    if local_hour(r["valid"])!=hour:continue
                    a=predict(r["T"],r["Td"],ref)["hour30_independent"][0]
                    b=max(-50,min(55,r["T"]-got["bias_c"]))
                    maxdiff=max(maxdiff,abs(a-b))
                    if abs(a-b)>1e-9:raise ValueError("prediction_parity")
                    n+=1;err0+=abs(r["T"]-r["obs_T"]);err1+=abs(b-r["obs_T"]);active+=got["hour_active"]
                    dates.add(local_day(r["valid"]));hours.add(r["valid"])
    if n<100:raise ValueError("insufficient_replay")
    return dict(schema="wawp-hour30-historical-arithmetic-parity-v1",n=n,days=len(dates),unique_valid_hours=len(hours),active_hour_pairs=active,max_abs_prediction_difference_c=maxdiff,raw_mae_c=err0/n,corrected_mae_c=err1/n,receipt_verified=False,scope="same historical joint T/Td complete-case cohort; eligibility arithmetic only; no fabricated receipt timestamps")

def rainfall(w):
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from scripts.research_astra_robust_lag import times
    data,qc=collect_from_approved_archives(w/"drive",w/"release",w/"checkpoint.db.zst")
    # Direct hourly label only, fixed lag3, no 2026 test rows. Prior state rain
    # retains the historical causal reconstruction assumption; not certified live.
    rr=[b for _,b in data["direct_hourly_60"]]
    specs={"state":(),"pressure":("pressure_raw",),"wind":("wind",),"thermodynamic":("thermo",),"all":("pressure_raw","wind","thermo"),"all_except_pressure":("wind","thermo"),"all_except_wind":("pressure_raw","thermo"),"all_except_thermodynamic":("pressure_raw","wind")}
    def X(rows,keys):
        return np.asarray([r["clock"]+r["state"]+[v for k in keys for v in r[k]] for r in rows],float)
    def compare(rows):
        tr,se,_=h.partition(rows);y=h.labels(tr,.5);z=h.labels(se,.5)
        support=dict(train_n=len(tr),selection_n=len(se),train_events=int(y.sum()),selection_events=int(z.sum()),selection_wet_dates=len({r["day"] for r,v in zip(se,z) if v}))
        if not h.trainable(tr,y) or not h.eligible(se,z):return dict(status="insufficient_support",**support)
        pred={}
        for name,keys in specs.items():
            model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=h.SEED))
            model.fit(X(tr,keys),y);pred[name]=model.predict_proba(X(se,keys))[:,1]
        ts=times(se)
        def delta(a,b):
            d=(pred[a]-z)**2-(pred[b]-z)**2
            return dict(brier_gain=float(d.mean()),intervals={str(k):paired_interval(list(zip(ts,d.tolist())),width=k) for k in (7,14,28)})
        return dict(status="development_only",**support,metrics={k:h.scores(z,p) for k,p in pred.items()},incremental={k:delta("state",k) for k in ("pressure","wind","thermodynamic","all")},conditional={k:delta("all_except_"+k,"all") for k in ("pressure","wind","thermodynamic")})
    return dict(schema="wawp-direct-hourly-lag3-predictor-ablation-v1",scope="2025 train/selection only",all_direct_hourly=compare(rr),original_only=compare([r for r in rr if r["source"]=="original_hourly"]),source_counts=dict(Counter(r["source"] for r in rr)),locked_atmospheric_pairs_accessed=0,receipt_verified=False,notes=["Hourly interval-ending targets, no reconstructed minute target labels; original and normalized checkpoint provenance distinguished","Past-only state retains historical rain-counter reconstruction assumption; no real measurement compatibility inferred","Moisture/temperature/RH jointly in thermodynamic group; correlated predictors, not causal effects","Fixed logistic settings, no threshold selection, no 2026 reuse, no promotion","Intervals nominal exploratory, withheld if fewer than eight populated blocks"])
