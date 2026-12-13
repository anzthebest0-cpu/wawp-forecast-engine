"""One-time exploratory WAWP satellite/checkpoint verification. Aggregate-only."""
import argparse, hashlib, io, json, math, sqlite3, sys, zipfile
from pathlib import Path
import numpy as np
import pandas as pd

ZIP_SHA="8947304d6336e9d51a8acbbbad24f1ad445d940e9bd141723ad58fe27f61d382"
CHECKPOINT_SHA="96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa"
STATION="Bandara_Sangia_Ni_Bandera"
FIELDS=["imerg_nearest_mm","imerg_25km_mean_mm","gsmap_nearest_mm","gsmap_25km_mean_mm"]
TZ="Asia/Makassar"
SEED=20261213

def digest(p):
    with open(p,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def sat_read(p):
    if digest(p)!=ZIP_SHA: raise ValueError("satellite identity")
    with zipfile.ZipFile(p) as z:
        info=z.getinfo("satellite_hourly_end_utc.csv")
        if info.file_size>8_000_000: raise ValueError("csv cap")
        d=pd.read_csv(io.BytesIO(z.read(info)))
    a=pd.to_datetime(d.interval_start_utc,utc=True,errors="raise")
    b=pd.to_datetime(d.interval_end_utc,utc=True,errors="raise")
    if len(d)!=102984 or not (b-a==pd.Timedelta(hours=1)).all() or b.duplicated().any() or not (b.diff().dropna()==pd.Timedelta(hours=1)).all(): raise ValueError("satellite clock")
    d.index=pd.DatetimeIndex(b)
    d=d[FIELDS+["gsmap_cached_available"]].apply(pd.to_numeric,errors="raise")
    if not np.isfinite(d[FIELDS[:2]].to_numpy()).all():raise ValueError("IMERG finite")
    if not (d.gsmap_cached_available.isin([0,1])).all():raise ValueError("availability flag")
    g=d.gsmap_cached_available==1
    if g.sum()!=14400 or not np.isfinite(d.loc[g,FIELDS[2:]].to_numpy()).all() or not d.loc[~g,FIELDS[2:]].isna().all().all():raise ValueError("GSMaP mask")
    if (d[FIELDS]<0).any().any() or np.isinf(d[FIELDS].to_numpy()).any():raise ValueError("satellite range")
    return d[FIELDS]

def obs_read(db):
    with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True) as c:
        if c.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("sqlite integrity")
        rows=c.execute("SELECT obs_time,rain_1h FROM awos_observations WHERE location=? ORDER BY obs_time",(STATION,)).fetchall()
    if not 40000<=len(rows)<=50000:raise ValueError("station row count")
    t=pd.to_datetime([r[0] for r in rows],utc=True,errors="raise")
    if t.duplicated().any() or not (t==t.floor("h")).all():raise ValueError("station timestamp")
    v=pd.to_numeric(pd.Series([r[1] for r in rows]),errors="coerce").to_numpy(dtype=float)
    good=np.isfinite(v)&(v>=0)&(v<=500)
    return pd.Series(np.where(good,v,np.nan),index=t,name="awos_mm"),{"station_rows":len(rows),"station_valid_rain_rows":int(good.sum()),"station_invalid_or_missing_rain_rows":int((~good).sum())}

def clock(start,end):
    a=pd.Timestamp(start,tz=TZ).tz_convert("UTC")
    b=(pd.Timestamp(end,tz=TZ)+pd.Timedelta(days=1)).tz_convert("UTC")
    return pd.date_range(a+pd.Timedelta(hours=1),b,freq="h")

def aggregate(d,h):
    if len(d)%h:raise ValueError("partial cohort")
    idx=d.index
    if not (idx[1:]-idx[:-1]==pd.Timedelta(hours=1)).all():raise ValueError("nonregular")
    # Every column must have the full aligned accumulation support.
    g=np.arange(len(d))//h
    sums=d.groupby(g).sum(min_count=h)
    sums.index=idx[h-1::h]
    return sums

def div(a,b):return float(a/b) if b else None
def score(y,x,thr):
    a=y>=thr;b=x>=thr
    hit=int((a&b).sum());miss=int((a&~b).sum());fa=int((~a&b).sum());cn=int((~a&~b).sum())
    return dict(threshold_mm=thr,hits=hit,misses=miss,false_alarms=fa,correct_negatives=cn,observed_events=hit+miss,pod=div(hit,hit+miss),far=div(fa,hit+fa),csi=div(hit,hit+miss+fa),frequency_bias=div(hit+fa,hit+miss))

def interval(x,y,days,thr):
    # Nonoverlapping fixed seven-day calendar blocks, paired resampling; exploratory.
    block=((days-days.min()).days//7).to_numpy()
    nblocks=int(block.max())+1
    active=np.unique(block)
    if len(active)<8:return None
    def counts(p):
        a=y>=thr;b=p>=thr
        return np.stack([np.bincount(block,weights=v.astype(float),minlength=nblocks) for v in (a&b,a&~b,~a&b)])
    return counts(x),active

def contrast(d,f1,f2,thr):
    y=d.awos_mm.to_numpy();a=d[f1].to_numpy();b=d[f2].to_numpy()
    days=(d.index-pd.Timedelta(nanoseconds=1)).tz_convert(TZ).normalize()
    v=interval(a,y,days,thr);w=interval(b,y,days,thr)
    if v is None or w is None:return None
    aa,active=v;bb,_=w
    if sum(aa[0]+aa[1])==0:return None
    rng=np.random.default_rng(SEED)
    draws=rng.choice(active,(5000,len(active)),replace=True)
    def ratios(c):
        s=c[:,draws].sum(axis=2)
        return np.divide(s[0],s.sum(axis=0),out=np.full(len(draws),np.nan),where=s.sum(axis=0)>0)
    delta=ratios(aa)-ratios(bb);ok=np.isfinite(delta)
    if ok.sum()<4750:return dict(valid_replicates=int(ok.sum()),ci95=None)
    return dict(csi_difference=score(y,a,thr)["csi"]-score(y,b,thr)["csi"],ci95=[float(x) for x in np.quantile(delta[ok],[.025,.975])],calendar_blocks=int(len(active)),valid_replicates=int(ok.sum()))

def evaluate(d,fields,thresholds,h):
    z=aggregate(d[["awos_mm"]+fields],h)
    p=z.dropna()
    days=(p.index-pd.Timedelta(nanoseconds=1)).tz_convert(TZ).normalize()
    if p.empty:return dict(expected_windows=len(z),common_complete_windows=0)
    y=p.awos_mm.to_numpy()
    out=dict(expected_windows=len(z),awos_complete_windows=int(z.awos_mm.notna().sum()),satellite_complete_windows={f:int(z[f].notna().sum()) for f in fields},common_complete_windows=len(p),common_days=int(days.nunique()),observed_wet_days_primary=int(days[y>=thresholds[0]].nunique()),products={})
    for f in fields:
        x=p[f].to_numpy();e=x-y
        out["products"][f]=dict(mae_mm=float(np.abs(e).mean()),rmse_mm=float(np.sqrt((e**2).mean())),mean_bias_mm=float(e.mean()),amount_ratio=div(x.sum(),y.sum()),metrics=[score(y,x,t) for t in thresholds])
    comparisons=[(fields[0],fields[1])]
    if len(fields)==4:comparisons.extend([(fields[0],fields[2]),(fields[1],fields[3]),(fields[2],fields[3])])
    out["paired_csi_primary_contrasts"]={f"{a}_minus_{b}":contrast(p,a,b,thresholds[0]) for a,b in comparisons}
    return out

def selftest():
    idx=clock("2024-01-01","2024-01-01")
    assert len(idx)==24 and idx[0].hour==17 and idx[-1].hour==16
    d=pd.DataFrame({"awos_mm":np.ones(24),FIELDS[0]:np.ones(24),FIELDS[1]:np.ones(24)},index=idx)
    d.iloc[1,0]=np.nan
    assert aggregate(d,3).awos_mm.isna().sum()==1
    assert evaluate(d,FIELDS[:2],[.5],1)["common_complete_windows"]==23
    assert evaluate(d,FIELDS[:2],[1.5],3)["common_complete_windows"]==7
    assert evaluate(d,FIELDS[:2],[5],24)["common_complete_windows"]==0
    s=score(np.array([1,1,0,0]),np.array([1,0,1,0]),.5)
    assert (s["hits"],s["misses"],s["false_alarms"],s["correct_negatives"])==(1,1,1,1)
    assert score(np.zeros(2),np.zeros(2),.5)["csi"] is None
    print("Clock, complete-window, missingness and contingency invariants passed")

def main():
    p=argparse.ArgumentParser();p.add_argument("--selftest",action="store_true");p.add_argument("--sat",type=Path);p.add_argument("--checkpoint",type=Path);p.add_argument("--db",type=Path);p.add_argument("--out",type=Path);a=p.parse_args()
    if a.selftest:selftest();return
    if digest(a.checkpoint)!=CHECKPOINT_SHA:raise ValueError("checkpoint identity")
    sat=sat_read(a.sat);obs,qc=obs_read(a.db)
    results={}
    for name,start,end,fields in [("imerg_long","2021-07-20","2025-09-30",FIELDS[:2]),("paired","2024-01-02","2025-08-31",FIELDS)]:
        idx=clock(start,end)
        d=sat.reindex(idx)[fields].join(obs.reindex(idx))
        results[name]={"calendar":name,"window_end":"WITA-aligned, UTC labels","scales":{str(h):evaluate(d,fields,thr,h) for h,thr in [(1,[.5,.1,1,5]),(3,[1.5,.5,3,10]),(24,[5,1,10,20])]}}
    out=dict(schema="wawp-satellite-checkpoint-exploratory-v1",status="exploratory_only",source_qc=qc,results=results,satellite_sha256=ZIP_SHA,checkpoint_sha256=CHECKPOINT_SHA,raw_station_rows_exported=0,limitations=["Normalized historical checkpoint, original gauge clock/unit/source era unconfirmed; provisional interval semantics","GSMaP cached negative-to-zero handling, no original quality masks","Nearest-cell versus 25 km area sensitivity, not interchangeable point truth","Gauge adjustment independence unverified","Fixed historical cohorts, exploratory thresholds and nominal block intervals, not prospective or causal","No lag or footprint selection; no new datasets or operational changes"])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print("Exploratory aggregate prepared")
if __name__=="__main__":
    try:main()
    except Exception:
        print("Comparison blocked or failed; private source details withheld",file=sys.stderr)
        raise SystemExit(1) from None
