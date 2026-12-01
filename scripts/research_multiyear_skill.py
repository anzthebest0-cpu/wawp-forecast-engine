"""Research-only chronological verification of the continuous historical stream.

No run initialization/lead claims and no production writes. Aggregate results only.
"""
import argparse
import json
from itertools import combinations
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

MODELS = ("ECMWF_HRES", "GFS_GLOBAL", "ICON_SEAMLESS", "GEM_GLOBAL",
          "CMA_GRAPES_GLOBAL", "JMA_GSM", "METEOFRANCE_ARPEGE_WORLD",
          "UKMO_GLOBAL_10KM")
PARAMS = {"temperature": (-10,55), "dewpoint": (-30,45),
          "pressure": (850,1100), "wind_speed": (0,150),
          "wind_dir": (0,360), "rain": (0,300)}
LOC = "Bandara_Sangia_Ni_Bandera"
FOLDS = [("2024","2024-01-01","2025-01-01"),
         ("2025","2025-01-01","2026-01-01"),
         ("2026H1","2026-01-01","2026-07-01")]
SEASONS = ("DJF","MAM","JJA","SON")

def seasons(index):
    return np.asarray([SEASONS[(m % 12)//3] for m in index.month])

def diff(a,b,circular=False):
    d=np.asarray(a)-np.asarray(b)
    return (d+180)%360-180 if circular else d

def center(x,w,circular=False):
    if circular:
        radians=np.deg2rad(x)
        u=np.sin(radians)@w; v=np.cos(radians)@w
        out=np.mod(np.rad2deg(np.arctan2(u,v)),360)
        # Defined only when members have a non-degenerate resultant.
        return np.where(np.hypot(u,v)>1e-8,out,np.nan)
    return x@w

def metrics(pred,y,circular=False):
    d=diff(pred,y,circular)
    valid=np.isfinite(d)
    if not valid.all():
        # Do not compare artificially smaller cohorts.
        return {"n":int(valid.sum()),"mae":None,"bias":None,"rmse":None}
    if not len(d):
        return {"n":0,"mae":None,"bias":None,"rmse":None}
    return {"n":len(d),"mae":float(np.mean(np.abs(d))),
            "bias":float(np.mean(d)),"rmse":float(np.sqrt(np.mean(d*d)))}

def events(p,y,threshold):
    actual=y>=threshold; predicted=p>=.5
    h=int(np.sum(actual&predicted)); m=int(np.sum(actual&~predicted))
    f=int(np.sum(~actual&predicted))
    return {"n":len(y),"events":int(actual.sum()),"hits":h,"misses":m,
            "false_alarms":f,"brier":float(np.mean((p-actual)**2)),
            "csi":h/(h+m+f) if h+m+f else None}

def load(db):
    with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as conn:
        # Exact prior source contract (continuous UTC targets).
        query="""SELECT f.model,f.forecast_time AS t,
        f.temperature AS f_temperature,f.dewpoint AS f_dewpoint,
        f.pressure_msl AS f_pressure,f.wind_speed AS f_wind_speed,
        f.wind_dir AS f_wind_dir,f.rain AS f_rain,
        f.precipitation AS f_total,
        f.cloud_cover,f.cloud_cover_low,f.cloud_cover_mid,f.cloud_cover_high,
        f.weather_code,f.lifted_index,
        o.temperature AS o_temperature,o.dewpoint AS o_dewpoint,
        o.pressure AS o_pressure,o.wind_speed AS o_wind_speed,
        o.wind_dir AS o_wind_dir,o.rain_1h AS o_rain
        FROM openmeteo_forecasts f JOIN awos_observations o
          ON o.location=f.location AND o.obs_time=f.forecast_time
        WHERE f.location=? AND f.run_init_utc='historical_forecast_api'
          AND f.forecast_time>='2023-01-01 00:00:00'
          AND f.forecast_time<'2026-07-01 00:00:00'
          AND f.model IN (?,?,?,?,?,?,?,?)"""
        d=pd.read_sql_query(query,conn,params=(LOC,*MODELS))
    d["time"]=pd.to_datetime(d.t,errors="coerce",utc=True)
    dupe=d.duplicated(["model","time"],keep=False)
    audit={"exact_join_rows":len(d),"duplicate_rows":int(dupe.sum()),
           "invalid_time":int(d.time.isna().sum())}
    d=d.loc[~dupe & d.time.notna()].copy()
    for p in PARAMS:
        for prefix in ("f_","o_"):
            col=prefix+p
            d[col]=pd.to_numeric(d[col],errors="coerce")
    # Quarantine physically contradictory temperature/dew-point pairs.
    for prefix in ("f_","o_"):
        mask=d[prefix+"dewpoint"]>d[prefix+"temperature"]+.2
        d.loc[mask,[prefix+"temperature",prefix+"dewpoint"]]=np.nan
    for p,(lo,hi) in PARAMS.items():
        for prefix in ("f_","o_"):
            col=prefix+p
            d.loc[~d[col].between(lo,hi),col]=np.nan
    # A wind direction is not comparable for calm winds.
    for prefix in ("f_","o_"):
        d.loc[~(d[prefix+"wind_speed"]>=2),prefix+"wind_dir"]=np.nan
        d[prefix+"wind_dir"] %= 360
    # Use the historical rain contract from rainfall_shadow_replay.
    # Preserve explicitly unknown precipitation separately; never fill it.
    invalid_cloud=np.zeros(len(d),dtype=bool)
    for col in ("cloud_cover","cloud_cover_low","cloud_cover_mid","cloud_cover_high"):
        v=pd.to_numeric(d[col],errors="coerce")
        invalid_cloud |= (v.notna()&~v.between(0,100)).to_numpy()
    li=pd.to_numeric(d.lifted_index,errors="coerce")
    wc=pd.to_numeric(d.weather_code,errors="coerce")
    wmo=(0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99)
    bad_rain=invalid_cloud | (li.notna()&li.abs().gt(30)).to_numpy() | (wc.notna()&~wc.isin(wmo)).to_numpy()
    total=pd.to_numeric(d.f_total,errors="coerce")
    audit["rain_total_missing"]=int(total.isna().sum())
    audit["rain_total_disagreement"]=int((total.notna() & d.f_rain.notna() & ((total-d.f_rain).abs()>.01)).sum())
    # The historical rain column has known prior audit provenance; do not
    # claim this is independent of legacy schema or native cadence.
    d.loc[bad_rain,"f_rain"]=np.nan
    audit["rain_hard_anomaly_rows"]=int(bad_rain.sum())
    return d,audit

def cohort(d,p,models=MODELS):
    v=d.pivot(index="time",columns="model",values="f_"+p).reindex(columns=models)
    o=d.groupby("time")["o_"+p].agg(["min","max"])
    v["obs"]=o["min"].where((o["max"]-o["min"]).abs()<1e-8)
    coverage={m:int(v[m].notna().sum()) for m in models}
    return v.dropna().sort_index(),coverage

def evaluate(v,p,start,end,models=MODELS):
    start,end=pd.Timestamp(start,tz="UTC"),pd.Timestamp(end,tz="UTC")
    train=v[v.index<start]; test=v[(v.index>=start)&(v.index<end)]
    result={"train_hours":len(train),"test_hours":len(test),
            "train_days":int(train.index.normalize().nunique()),
            "test_days":int(test.index.normalize().nunique())}
    if len(train)<100 or len(test)<100 or result["train_days"]<30:
        result["status"]="insufficient_complete_support";return result
    a=train[list(models)].to_numpy(); b=test[list(models)].to_numpy()
    y0=train.obs.to_numpy(); y=test.obs.to_numpy()
    circular=p=="wind_dir"; weights=np.ones(len(models))/len(models)
    result["raw_models"]={m:metrics(b[:,i],y,circular) for i,m in enumerate(models)}
    result["season_raw_models"]={}
    season=seasons(test.index)
    for s in SEASONS:
        idx=season==s
        result["season_raw_models"][s]={m:metrics(b[idx,i],y[idx],circular) for i,m in enumerate(models)}
    raw=center(b,weights,circular)
    preds={"equal_raw":raw}
    errors=np.mean(np.abs(diff(a,y0[:,None],circular)),axis=0)
    inverse=1/np.maximum(errors,.05)
    fitted=.5*weights+.5*inverse/inverse.sum()
    preds["frozen_inverse_error"]=center(b,fitted,circular)
    result["fit_weights"]={m:float(w) for m,w in zip(models,fitted)}
    if p not in ("rain","wind_dir"):
        # Long-term per-model signed bias (median residual), independent of test.
        bias=np.median(y0[:,None]-a,axis=0)
        annual=b+bias
        adjusted=annual.copy()
        s_train=seasons(train.index)
        result["season_fit_support"]={}
        for s in SEASONS:
            idx=s_train==s
            n=int(idx.sum()); days=int(train.index[idx].normalize().nunique())
            result["season_fit_support"][s]={"hours":n,"days":days,"active":n>=100 and days>=15}
            if n>=100 and days>=15:
                local=np.median(y0[idx,None]-a[idx],axis=0)
                adjusted[season==s]=b[season==s]+.5*bias+.5*local
        if p=="wind_speed":
            annual=np.maximum(annual,0);adjusted=np.maximum(adjusted,0)
        preds.update(annual_bias=center(annual,weights),seasonal_bias=center(adjusted,weights))
    result["ensemble"]={name:metrics(pred,y,circular) for name,pred in preds.items()}
    result["season_ensemble"]={s:{name:metrics(pred[season==s],y[season==s],circular)
                                 for name,pred in preds.items()} for s in SEASONS}
    if p=="rain":
        result["thresholds"]={}
        for threshold in (1.5,5.0):
            vals=(b>=threshold).astype(float)
            result["thresholds"][str(threshold)]={
                "models":{m:events(vals[:,i],y,threshold) for i,m in enumerate(models)},
                "raw_vote":events(vals@weights,y,threshold),
                "inverse_mae_vote":events(vals@fitted,y,threshold),
                "climatology":events(np.full(len(y),np.mean(y0>=threshold)),y,threshold)}
    return result


def availability_cohort(d,p):
    """Choose a fixed model set only by calendar-period availability, not loss."""
    v=d.pivot(index="time",columns="model",values="f_"+p).reindex(columns=MODELS)
    o=d.groupby("time")["o_"+p].agg(["min","max"])
    v["obs"]=o["min"].where((o["max"]-o["min"]).abs()<1e-8)
    v=v.sort_index()
    periods=[("2023","2023-01-01","2024-01-01"),*FOLDS]
    masks=[(v.index>=pd.Timestamp(a,tz="UTC"))&(v.index<pd.Timestamp(b,tz="UTC")) for _,a,b in periods]
    avail=v[list(MODELS)].notna().to_numpy() & v.obs.notna().to_numpy()[:,None]
    days=v.index.normalize()
    coverage={name:{m:int(avail[mask,i].sum()) for i,m in enumerate(MODELS)}
              for (name,_,_),mask in zip(periods,masks)}
    sizes=np.array([8760,8784,8760,4344])
    # Prefer largest fixed set. Require at least 500 complete hours and 30
    # distinct days in each calendar holdout and the 2023 training period.
    for n in range(len(MODELS),2,-1):
        candidates=[]
        for indices in combinations(range(len(MODELS)),n):
            ok=avail[:,indices].all(axis=1)
            counts=[int((ok&mask).sum()) for mask in masks]
            if min(counts)<500:continue
            if min(days[ok&mask].nunique() for mask in masks)<30:continue
            candidates.append((min(np.array(counts)/sizes),sum(counts),indices))
        if candidates:
            _,_,indices=max(candidates,key=lambda x:(x[0],x[1],tuple(-i for i in x[2])))
            models=tuple(MODELS[i] for i in indices)
            return models,v[list(models)+["obs"]].dropna(),coverage
    return (),None,coverage

def summarize_folds(folds):
    summary={}
    for name,row in folds.items():
        if "ensemble" not in row:
            summary[name]=row;continue
        rank=sorted(row["raw_models"],key=lambda k:row["raw_models"][k]["mae"])
        summary[name]={"n":row["test_hours"],"top":rank[:3],
               "best_mae":row["raw_models"][rank[0]]["mae"],
               "ensemble_mae":{k:v["mae"] for k,v in row["ensemble"].items()}}
        if "thresholds" in row:
            summary[name]["rain_events"]={k:{a:t[a] for a in ("raw_vote","climatology")} for k,t in row["thresholds"].items()}
    return summary

def self_test():
    assert np.allclose(diff([359,1],[1,359],True),[-2,2])
    assert np.allclose(diff(center(np.array([[359,1]]),np.array([.5,.5]),True),0,True),0,atol=1e-7)
    assert events(np.array([1,0,1,0]),np.array([2,2,0,0]),1.5)["csi"]==1/3
    times=pd.date_range("2023-01-01", "2024-02-01",freq="h",tz="UTC")
    data=pd.DataFrame({m:np.full(len(times),28.) for m in MODELS},index=times)
    data["obs"]=27.
    result=evaluate(data,"temperature","2024-01-01","2025-01-01")
    assert result["ensemble"]["annual_bias"]["mae"]==0
    assert result["ensemble"]["equal_raw"]["mae"]==1
    # Future test observations must never change frozen training parameters.
    changed=data.copy();changed.loc[changed.index.year==2024,"obs"]=10.
    result2=evaluate(changed,"temperature","2024-01-01","2025-01-01")
    assert result["fit_weights"]==result2["fit_weights"]
    print("synthetic chronology, bias, wrap and event checks passed")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--db",type=Path);parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    if args.self_test:self_test();return
    if not args.db or not args.out:parser.error("--db and --out required")
    d,audit=load(args.db)
    if not len(d):raise ValueError("No exact historical pairs in verified snapshot")
    result={"scope":"retrospective continuous forecast stream; research only; no lead or receipt attribution",
            "models":MODELS,"utc_period":["2023-01-01","2026-07-01 exclusive"],
            "units":{"temperature":"C","dewpoint":"C","pressure":"hPa QFF",
                     "wind_speed":"kt","wind_dir":"degrees","rain":"mm/hour historical rain column"},
            "audit":audit,"parameters":{}}
    summary={}; availability_summary={}
    for p in PARAMS:
        v,coverage=cohort(d,p)
        folds={name:evaluate(v,p,start,end) for name,start,end in FOLDS}
        models,common,year_coverage=availability_cohort(d,p)
        chosen_folds={name:evaluate(common,p,start,end,models) for name,start,end in FOLDS} if models else {}
        result["parameters"][p]={"individual_valid_hours":coverage,
                                 "all_model_hours":len(v),"folds":folds,
                                 "annual_coverage":year_coverage,
                                 "availability_selected_models":models,
                                 "availability_selected_folds":chosen_folds}
        summary[p]=summarize_folds(folds)
        availability_summary[p]={"models":models,"annual_coverage":year_coverage,
                                 "folds":summarize_folds(chosen_folds)}
    result["summary"]=summary
    result["availability_summary"]=availability_summary
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("MULTIYEAR_SUMMARY "+json.dumps({"audit":audit,"summary":summary,"availability_summary":availability_summary},allow_nan=False))
if __name__=="__main__":main()
