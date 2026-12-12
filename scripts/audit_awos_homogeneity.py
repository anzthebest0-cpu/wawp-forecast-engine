"""AWOS installation homogeneity: fixed local calendar; no matched-event selection."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math
from pathlib import Path
import numpy as np
from scripts.audit_full_minute_archive import DAY,index,read_day,sha
from scripts.research_multiscale_minute_qc import accepted_era
WITA=dt.timedelta(hours=8);D=dt.timedelta(days=1)
FIELDS=("T","Td","RH","QNH","WS","RA")
def local_days():
    # Full 2025/26 study periods plus 2024 seasonal comparison.
    return [dt.date(y,1,1)+i*D for y in (2024,2025,2026) for i in range((dt.date(y+1,1,1)-dt.date(y,1,1)).days) if (y!=2024 or 9<=(dt.date(y,1,1)+i*D).month<=11) and dt.date(y,1,1)+i*D<dt.date(2026,11,23)]
def needed_days():
    return sorted({d for t in local_days() for d in (t-D,t)})
def pressure_harmonics(v):
    """Fit daily S1/S2 directly to actual local minute timestamps.
    Require >=1320 finite minutes and >=45 in every local hour.
    No imputation or assumption of equally spaced surviving samples.
    """
    v=np.asarray(v,float)
    if v.shape!=(24,60):raise ValueError("pressure minute shape")
    valid=np.isfinite(v)
    if valid.sum()<1320 or np.any(valid.sum(axis=1)<45):return {}
    t=np.arange(1440,dtype=float)[valid.ravel()]/60
    w=2*np.pi*t/24
    X=np.column_stack([np.ones(t.size),np.cos(w),np.sin(w),np.cos(2*w),np.sin(2*w)])
    c,_,rank,singular=np.linalg.lstsq(X,v[valid],rcond=None)
    if rank!=5 or singular[-1]<=0 or singular[0]/singular[-1]>10 or not np.isfinite(c).all():return {}
    return dict(S1_cos=float(c[1]),S1_sin=float(c[2]),S2_cos=float(c[3]),S2_sin=float(c[4]))
def group_day(d,previous,current):
    # Local midnight is preceding UTC 16:00.
    rows=[previous.get(m) for m in range(960,1440)]+[current.get(m) for m in range(960)]
    profiles={};out={};coverage={}
    for f in FIELDS:
        v=np.array([r[f] if r is not None and r.get(f) is not None else np.nan for r in rows]).reshape(24,60)
        n=np.isfinite(v).sum(axis=1);coverage[f]=int(n.sum())
        if f=="RA":
            # Rolling accumulation sampled only at hourly ending boundaries, never summed minute values.
            continue
        h=[float(np.mean(a[np.isfinite(a)])) if k>=45 else None for a,k in zip(v,n)]
        profiles[f]=h
        if sum(x is not None for x in h)>=22:out[f+"_daily_mean"]=float(np.mean([x for x in h if x is not None]))
        if all(x is not None for x in h):
            if f=="T":out["T_hourly_mean_range"]=max(h)-min(h)
        if f=="QNH":out.update(pressure_harmonics(v))
    wind=np.array([(r.get("WS"),r.get("WD")) if r is not None and r.get("WS") is not None and r.get("WD") is not None else (np.nan,np.nan) for r in rows],float)
    speed=wind[:,0];direction=wind[:,1];valid=np.isfinite(speed)&np.isfinite(direction)
    # Exclude calm direction from directional statistics; calm frequency based on speed alone.
    calm=np.isfinite(speed)&(speed==0);speed_ok=np.isfinite(speed)
    if speed_ok.sum()>=1320:out["calm_fraction"]=float(calm.sum()/speed_ok.sum())
    moving=valid&(speed>0)
    if valid.sum()>=1320:
        u=-speed[valid]*np.sin(np.deg2rad(direction[valid]));v=-speed[valid]*np.cos(np.deg2rad(direction[valid]))
        out["wind_u_kt"]=float(u.mean());out["wind_v_kt"]=float(v.mean())
        counts=np.bincount(np.floor(((direction[moving]+22.5)%360)/45).astype(int),minlength=8)
        out["wind_sectors"]=counts.tolist()
    # Hourly ending boundaries within local day: 01:00..23:00 plus 00:00 at its start
    # used as a clock-conditioned snapshot set, not local-day rainfall total.
    ra=[rows[i].get("RA") if rows[i] else None for i in range(0,1440,60)]
    finite=[x for x in ra if x is not None]
    if len(finite)==24:
        out["rain_snapshot_wet_fraction"]=sum(x>0 for x in finite)/24
        out["rain_snapshot_ge1_5_fraction"]=sum(x>=1.5 for x in finite)/24
        out["rain_snapshot_mean_mm"]=float(np.mean(finite))
    ra_min=[r.get("RA") for r in rows if r is not None and r.get("RA") is not None]
    if ra_min:
        out["rain_positive_reporting_values"]=sum(x>0 for x in ra_min)
        out["rain_off_tenth_grid"]=sum(abs(x*10-round(x*10))>1e-6 for x in ra_min if x>0)
    return out,profiles,coverage
def stats(v):
    if len(v)<10:return dict(n=len(v),mean=None,median=None,iqr=None)
    return dict(n=len(v),mean=float(np.mean(v)),median=float(np.median(v)),iqr=np.quantile(v,[.25,.75]).tolist())
def aggregate(records,expected):
    values=co.defaultdict(list);profile=co.defaultdict(lambda:[[] for _ in range(24)])
    coverage=co.Counter();sectors=np.zeros(8,dtype=int);positive=offgrid=0
    for out,prof,cov in records:
        coverage.update(cov)
        for k,v in out.items():
            if k=="wind_sectors":sectors+=v
            elif k=="rain_positive_reporting_values":positive+=v
            elif k=="rain_off_tenth_grid":offgrid+=v
            else:values[k].append(v)
        for f,h in prof.items():
            for i,x in enumerate(h):
                if x is not None:profile[f][i].append(x)
    summary={k:stats(v) for k,v in sorted(values.items())}
    harmonics={}
    for n in (1,2):
        a=summary.get(f"S{n}_cos",{}).get("mean");b=summary.get(f"S{n}_sin",{}).get("mean")
        if a is not None and b is not None:harmonics["S"+str(n)]=dict(amplitude_hPa=math.hypot(a,b),first_peak_local_hour=(math.atan2(b,a)*24/(2*math.pi*n))%(24/n) if math.hypot(a,b)>1e-9 else None,n=summary[f"S{n}_cos"]["n"])
    return dict(expected_local_days=expected,accepted_local_days=len(records),minute_coverage={f:coverage[f]/(expected*1440) for f in FIELDS},daily=summary,harmonics=harmonics,wind_direction_counts=sectors.tolist(),wind_direction_fraction=(sectors/sectors.sum()).tolist() if sectors.sum() else None,rain_reporting_positive_minutes=positive,rain_reporting_off_tenth_grid=offgrid,diurnal_hourly_means={f:[dict(n=len(v),mean=float(np.mean(v)) if len(v)>=10 else None) for v in h] for f,h in profile.items()})
def contrasts(groups):
    # Fixed 1–22 day subsets of September and November for equal calendar support.
    keys=("T_daily_mean","T_hourly_mean_range","Td_daily_mean","RH_daily_mean","QNH_daily_mean","WS_daily_mean","calm_fraction","wind_u_kt","wind_v_kt","rain_snapshot_wet_fraction")
    result={}
    for k in keys:
        dif={}
        for y in (2024,2025,2026):
            a=groups[f"{y}-09_1_22"]["daily"].get(k,{});b=groups[f"{y}-11_1_22"]["daily"].get(k,{})
            if min(a.get("n",0),b.get("n",0))>=15 and a.get("mean") is not None and b.get("mean") is not None:
                dif[str(y)]=b["mean"]-a["mean"]
        result[k]=dict(nov_minus_sep=dif,relocation_year_minus_2024=dif["2025"]-dif["2024"] if {"2025","2024"}<=dif.keys() else None,relocation_year_minus_2026=dif["2025"]-dif["2026"] if {"2025","2026"}<=dif.keys() else None)
    return result
def audit(drive,release):
    dm,rm=index(drive,DAY),index(release,DAY);qc=co.Counter();headers=co.defaultdict(co.Counter)
    cached={};groups=co.defaultdict(list);expected=co.Counter()
    def fetch(d):
        k=d.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if p is None:qc["missing_utc_files"]+=1;return {},None
        if k in dm and k in rm and sha(dm[k])!=sha(rm[k]):qc["conflicting_utc_files"]+=1;return {},None
        try:rows,q,era,ok=read_day(p,d)
        except UnicodeError:qc["encoding_rejected"]+=1;return {},None
        if not ok or not accepted_era(era):qc["unsupported_utc_headers"]+=1;return {},None
        qc["accepted_utc_files"]+=1;headers[d.strftime("%Y-%m")][sha_header(era)]+=1
        qc["conflicting_minute_timestamps"]+=q.get("conflicting_timestamps",0)
        return rows,era
    for d in local_days():
        month=d.strftime("%Y-%m")
        tags=[month]
        if d.month in (9,11) and d.day<=22:tags.append(month+"_1_22")
        for t in tags:expected[t]+=1
        for k in (d-D,d):
            if k not in cached:cached[k]=fetch(k)
        a,ae=cached[d-D];b,be=cached[d]
        if ae and be and ae==be:
            rec=group_day(d,a,b)
            for t in tags:groups[t].append(rec)
        else:qc["withheld_local_days"]+=1
        cached={d:cached[d]}
    summaries={k:aggregate(groups[k],n) for k,n in sorted(expected.items())}
    return dict(schema="wawp-phase5r4b2r4b-p2-homogeneity-v2",status="descriptive_audit_no_promotion",local_calendar="WITA UTC+8",transition_window="2025-10-01 through 2025-10-31, approximate personnel recollection",qc=dict(qc),header_groups_by_month={k:dict(v) for k,v in headers.items()},monthly=summaries,seasonal_contrasts=contrasts(summaries),notes=["Fixed local calendar, independent of event manifests. No cohort identities or case features retrieved. No external atmospheric data.","Monthly day-weighted means: >=45 finite minutes per hour and >=22 hours per daily mean; temperature range requires 24 qualified hours; pressure S1/S2 fitted to original WITA minute timestamps, >=1320 finite minutes and >=45 per hour, full-rank design condition number <=10. Wind directions excluded at calm. Hourly rain snapshots not daily rainfall totals or independent gauge validation.","Sep/Nov days 1–22 contrasts require >=15 qualified daily means per period, not causal or changepoint tests. 2024 and 2026 are descriptive seasonal comparators, weather interannual variability remains confounded; October is uncertain transition, not assigned to either installation.","Header hashes represent encoding, not sensor identity. Tenth-grid reporting does not establish gauge tip size. No equivalence claims or correction of archived values."])
def sha_header(s):
    import hashlib
    return hashlib.sha256(s.encode()).hexdigest()[:16]
def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();r=audit(a.drive,a.release)
    if r["qc"].get("accepted_utc_files",0)<500:raise ValueError("insufficient archive support for audit")
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k not in ("monthly","header_groups_by_month")},allow_nan=False),flush=True)
    # Aggregate comparison only; no daily records.
    print(json.dumps({"seasonal_months":{k:{x:v[x] for x in ("expected_local_days","accepted_local_days","minute_coverage","daily","harmonics","wind_direction_fraction")} for k,v in r["monthly"].items() if k.endswith("_1_22")}},allow_nan=False),flush=True)
if __name__=="__main__":main()
