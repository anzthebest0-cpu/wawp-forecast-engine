"""Offline continuous-stream and original-cycle transfer study; aggregate outputs only."""
from __future__ import annotations

import argparse
import json
import sqlite3
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from scripts import research_multiyear_skill as multi
from src import shadow_research as shadow

PARAMETERS = {"temperature": "temperature_2m", "dewpoint": "dew_point_2m",
              "pressure": "pressure_msl", "wind_speed": "wind_speed_10m"}
WINDOWS = (14, 30, 60, 90)
# IFS 9km deliberately excluded: no historical prior for that feed identity.
TRANSFER = tuple(m for m in shadow.CORE if m != "ECMWF_IFS_9KM")
EXACT_FOLDS = (("Jun-Aug", "2026-06-01", "2026-09-01"),
               ("Sep-Oct", "2026-09-01", "2026-11-01"),
               ("November", "2026-11-01", "2026-11-24"))


def fit_prior(residuals):
    """Per-feed pooled and season medians; seasonal shrinkage fixed at 50%."""
    residuals = residuals.dropna().sort_index()
    if len(residuals) < 100 or residuals.index.normalize().nunique() < 30:
        return None
    annual = float(residuals.median())
    seasonal = {}
    for season in multi.SEASONS:
        local = residuals[multi.seasons(residuals.index) == season]
        if len(local) >= 100 and local.index.normalize().nunique() >= 15:
            seasonal[season] = (annual + float(local.median())) / 2
        else:
            seasonal[season] = annual
    return annual, seasonal


def fit_recent(residuals, cutoff, days):
    """Use only observed valid times strictly preceding cutoff, equally by hour."""
    lower = cutoff - pd.Timedelta(days=days)
    r = residuals.loc[(residuals.index >= lower) & (residuals.index < cutoff)]
    # Original cycles repeat verifying hours; collapse each before fitting.
    r = r.groupby(level=0).median().dropna()
    if len(r) < 40 or r.index.normalize().nunique() < min(15, max(10, days//2)):
        return None
    if r.index.max() - r.index.min() < pd.Timedelta(days=days/2):
        return None
    return r.median().to_numpy()


def metric(p, y):
    if not len(y):
        return None
    return float(np.mean(np.abs(p-y)))


def aggregate(x, p):
    # Equal weights: each member here is an independent forecast family.
    if p == "wind_speed":
        x = np.maximum(x, 0)
    return np.mean(x, axis=1)


def prior_arrays(priors, members, valid):
    annual = np.array([priors[m][0] for m in members])
    seasonal = np.array([[priors[m][1][s] for m in members] for s in multi.seasons(valid)])
    return annual, seasonal


def evaluate(base, test, members, p, priors, *, exact=False):
    """Frozen long bias + daily/lead-specific recent corrections on paired rows."""
    if test.empty or any(priors.get(m) is None for m in members):
        return {"status": "missing_test_or_prior", "n": len(test)}
    valid = pd.DatetimeIndex(test.valid)
    y = test.obs.to_numpy(); x = test[list(members)].to_numpy()
    annual, seasonal = prior_arrays(priors, members, valid)
    raw = aggregate(x, p); long = aggregate(x+seasonal, p)
    preds = {"raw": raw, "long_annual": aggregate(x+annual, p), "long_seasonal": long}
    fits = {days: np.zeros_like(x) for days in WINDOWS}
    active = {days: np.zeros(len(test), bool) for days in WINDOWS}
    # Cutoff = model init in the original-cycle archive; day start for the
    # stitched historical stream, whose actual historical receipt is unknown.
    residuals = base[list(members)].rsub(base.obs, axis=0)
    residuals.index = pd.DatetimeIndex(base.valid)
    for group in test.group.unique():
        bmask = base.group.to_numpy() == group
        rs = residuals.loc[bmask].sort_index()
        index = np.flatnonzero(test.group.to_numpy() == group)
        cutoffs = test.cutoff.iloc[index]
        for cutoff in cutoffs.unique():
            positions = index[(cutoffs == cutoff).to_numpy()]
            for days in WINDOWS:
                fit = fit_recent(rs, pd.Timestamp(cutoff), days)
                if fit is not None:
                    fits[days][positions] = fit
                    active[days][positions] = True
    summary = {"n":len(y), "unique_valid_hours":int(valid.nunique()),
               "days":int(valid.normalize().nunique()),
               "raw_mae":metric(raw,y), "long_annual_mae":metric(preds["long_annual"],y),
               "long_seasonal_mae":metric(long,y), "windows":{}}
    for days in WINDOWS:
        mask = active[days]
        short = aggregate(x+fits[days], p) # raw fallback
        mixed_bias=seasonal.copy();mixed_bias[mask]=.5*seasonal[mask]+.5*fits[days][mask]
        hybrid = aggregate(x+mixed_bias, p) # long fallback
        summary["windows"][str(days)] = {"active":int(mask.sum()),
            "active_unique_hours":int(valid[mask].nunique()),
            "short_all_mae":metric(short,y),"hybrid_all_mae":metric(hybrid,y),
            "raw_active_mae":metric(raw[mask],y[mask]),"long_active_mae":metric(long[mask],y[mask]),
            "short_active_mae":metric(short[mask],y[mask]),"hybrid_active_mae":metric(hybrid[mask],y[mask])}
    # Lead-stratified comparison and exact coverage for the predeclared 30-day method.
    mask=active[30];bias=seasonal.copy();bias[mask]=.5*seasonal[mask]+.5*fits[30][mask]
    hybrid30=aggregate(x+bias,p)
    summary["lead_groups"]={str(g): {"n":int((test.group==g).sum()),
        "active30":int((mask&(test.group==g).to_numpy()).sum()),
        "raw_mae":metric(raw[(test.group==g).to_numpy()], y[(test.group==g).to_numpy()]),
        "long_mae":metric(long[(test.group==g).to_numpy()], y[(test.group==g).to_numpy()]),
        "hybrid30_mae":metric(hybrid30[(test.group==g).to_numpy()], y[(test.group==g).to_numpy()])}
        for g in test.group.unique()}
    # Paired week-block uncertainty on the 30-day hybrid-vs-long delta. Collapse
    # repeated valid times before bootstrap so storms are not independent rows.
    delta=pd.Series(np.abs(long-y)-np.abs(hybrid30-y),index=valid).groupby(level=0).mean()
    weeks=delta.index.tz_convert(None).to_period("W-SUN")
    block=delta.groupby(weeks).agg(["sum","count"])
    summary["hybrid30_week_blocks"]=len(block)
    if len(block)>=8:
        rng=np.random.default_rng(20261201)
        draw=rng.integers(0,len(block),(1500,len(block)))
        boot=block["sum"].to_numpy()[draw].sum(axis=1)/block["count"].to_numpy()[draw].sum(axis=1)
        summary["hybrid30_long_delta_week_ci"]=[float(i) for i in np.quantile(boot,[.025,.975])]
    return summary


def stream_frame(v):
    frame=v.reset_index().rename(columns={"time":"valid"})
    frame["cutoff"]=frame.valid.dt.floor("D")
    frame["group"]="historical_stream"
    return frame


def historical(d):
    result={};transfer_priors={}
    for p in PARAMETERS:
        members,v,_=multi.availability_cohort(d,p)
        if not members:
            result[p]={"status":"no_fixed_cohort"};continue
        base=stream_frame(v);folds={}
        for label,start,end in multi.FOLDS:
            cutoff=pd.Timestamp(start,tz="UTC");end=pd.Timestamp(end,tz="UTC")
            train=v[v.index<cutoff];test=base[(base.valid>=cutoff)&(base.valid<end)].reset_index(drop=True)
            priors={m:fit_prior(train.obs-train[m]) for m in members}
            folds[label]=evaluate(base,test,members,p,priors)
        result[p]={"members":members,"folds":folds}
        # Independent feed-wise long priors; frozen strictly before Jan 1 2026.
        transfer_priors[p]={}
        for m in TRANSFER:
            sub=d[(d.model==m)&(d.time<pd.Timestamp("2026-01-01",tz="UTC"))].set_index("time")
            transfer_priors[p][m]=fit_prior(sub["o_"+p]-sub["f_"+p])
    return result,transfer_priors


def exact_observations(db, folder):
    with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as conn:
        query="""SELECT obs_time,temperature,dewpoint,pressure,wind_speed
             FROM awos_observations WHERE location=? AND obs_time>='2026-04-01'
             AND obs_time<'2026-11-24'"""
        frame=pd.read_sql_query(query,conn,params=(multi.LOC,))
    frame["time"]=pd.to_datetime(frame.obs_time,utc=True)
    if frame.time.duplicated().any():raise ValueError("duplicate DB observations")
    obs={t.to_pydatetime():{v:r[k] for k,v in PARAMETERS.items()} for t,r in frame.set_index("time").iterrows()}
    original,_=shadow.read_obs(folder)
    conflicts={p:0 for p in PARAMETERS.values()}
    for time,row in original.items():
        merged=obs.setdefault(time,{})
        for param in PARAMETERS.values():
            a=shadow.scalar(merged.get(param),param);b=shadow.scalar(row.get(param),param)
            if a is not None and b is not None and abs(a-b)>1e-5:
                conflicts[param]+=1;merged[param]=None
            else:merged[param]=b if b is not None else a
    return obs,conflicts


def original_runs(folder):
    runs={};bundles=0
    for f in sorted(Path(folder).glob("single-runs-*.zip")):
        manifest=shadow.verify_bundle(f);bundles+=1
        with zipfile.ZipFile(f) as z:
            for record in manifest['records']:
                if record['status']!='accepted':continue
                m=record['model'];init=shadow.parse_time(record['initialization_utc'])
                key=(m,init)
                if key in runs and runs[key][0]!=record['sha256']:
                    raise ValueError('conflicting accepted historical model payload')
                if key not in runs:runs[key]=(record['sha256'],json.loads(z.read(record['member'])),shadow.parse_time(record['retrieved_at_utc']))
    if bundles<1 or not runs:raise ValueError("missing source archive")
    return runs,bundles


def original_cycle_frames(runs,obs):
    rows={p:[] for p in PARAMETERS}
    for init in sorted({i for _,i in runs if i.hour in (0,12)}):
        if any((m,init) not in runs for m in TRANSFER):continue
        for group,leads in shadow.GROUPS.items():
            for lead in leads:
                valid=init+pd.Timedelta(hours=lead)
                if valid not in obs:continue
                for p,param in PARAMETERS.items():
                    y=shadow.obs_at(obs,valid,param)
                    a=[shadow.forecast_at(runs,m,init,lead,param) for m in TRANSFER]
                    if y is None or None in a:continue
                    rows[p].append(dict(zip(TRANSFER,a),obs=y,valid=valid,cutoff=init,group=group))
    return {p:pd.DataFrame(v,columns=[*TRANSFER,"obs","valid","cutoff","group"]) for p,v in rows.items()}


def exact_transfer(db,archive,obs_folder,priors):
    obs,conflicts=exact_observations(db,obs_folder)
    runs,bundles=original_runs(archive)
    frames=original_cycle_frames(runs,obs)
    result={"bundles":bundles,"accepted_unique_runs":len(runs),"obs_time_rows":len(obs),
            "obs_conflicting_fields_excluded":conflicts,"members":TRANSFER,"parameters":{}}
    for p,base in frames.items():
        folds={}
        for name,start,end in EXACT_FOLDS:
            a,b=pd.Timestamp(start,tz="UTC"),pd.Timestamp(end,tz="UTC")
            test=base[(base.cutoff>=a)&(base.cutoff<b)&(base.valid>=a)&(base.valid<b)].reset_index(drop=True)
            folds[name]=evaluate(base,test,TRANSFER,p,priors.get(p,{}),exact=True)
        result["parameters"][p]={"all_matched_rows":len(base),"folds":folds}
    return result


def self_test():
    times=pd.date_range("2023-01-01","2023-04-15",freq="h",tz="UTC")
    residual=pd.DataFrame({"A":np.ones(len(times)),"B":np.full(len(times),2.)},index=times)
    cutoff=pd.Timestamp("2023-04-01",tz="UTC")
    assert np.allclose(fit_recent(residual,cutoff,30),[1,2])
    residual.loc[residual.index>=cutoff]=999
    assert np.allclose(fit_recent(residual,cutoff,30),[1,2])
    assert fit_recent(residual.iloc[:3],cutoff,30) is None
    frame=pd.DataFrame({"A":27.,"B":26.,"obs":28.,"valid":times,"cutoff":times.floor("D"),"group":"all"})
    prior={"A":(1.,dict.fromkeys(multi.SEASONS,1.)),"B":(2.,dict.fromkeys(multi.SEASONS,2.))}
    test=frame[frame.valid>=cutoff].reset_index(drop=True)
    report=evaluate(frame,test,("A","B"),"temperature",prior)
    assert report["raw_mae"]==1.5 and report["long_seasonal_mae"]==0
    assert report["windows"]["30"]["active"]==len(test) and report["windows"]["30"]["hybrid_all_mae"]==0
    print("hybrid cutoff, active-support and fallback tests passed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true')
    for arg in ('db','archive','obs','out'):parser.add_argument('--'+arg,type=Path)
    args=parser.parse_args()
    if args.self_test:self_test();return
    if not all((args.db,args.archive,args.obs,args.out)):parser.error('all source paths and output required')
    d,audit=multi.load(args.db)
    continuous,priors=historical(d)
    # Keep continuous results visible even if exact-source validation fails.
    print('HYBRID_CONTINUOUS '+json.dumps(continuous,allow_nan=False),flush=True)
    exact=exact_transfer(args.db,args.archive,args.obs,priors)
    print('HYBRID_EXACT '+json.dumps(exact,allow_nan=False),flush=True)
    data={'research_only':True,'continuous':continuous,'exact':exact,'quality_audit':audit,
          'contract':'strict pre-cutoff observed residuals; fixed 50/50 hybrid; exact archive assumes +8h availability; not independent prospective evidence'}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(data,allow_nan=False,indent=2)+'\n')


if __name__=='__main__':main()
