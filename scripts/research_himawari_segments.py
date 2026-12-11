"""5R4B2a: verify selective Himawari segments against existing full-disk crops."""
from __future__ import annotations
import argparse,datetime as dt,json,re,tempfile,urllib.parse as p
from pathlib import Path
from scripts.probe_public_multiscale_archives import SAT,request,parse_listing
from scripts.repair_public_himawari_decode import decompress,header,BBOX,DATES
CAP=18_000_000
CANDIDATES=((6,),(5,6))
used=0

def get(url,limit):
    global used
    if used>=CAP:raise ValueError("transfer budget exhausted")
    data,_,_=request(url,min(limit,CAP-used))
    used+=len(data)
    return data

def compare(ref,trial):
    import numpy as np
    keys=("latitude","longitude","brightness_temperature_k")
    if any(ref[k].shape!=trial[k].shape for k in keys):
        return dict(status="shape_mismatch",reference_shape=list(ref[keys[0]].shape),trial_shape=list(trial[keys[0]].shape))
    mask=np.isfinite(ref["latitude"])&np.isfinite(ref["longitude"])
    tm=np.isfinite(trial["latitude"])&np.isfinite(trial["longitude"])
    if not np.array_equal(mask,tm):
        return dict(status="geolocation_mask_mismatch",reference_pixels=int(mask.sum()),trial_pixels=int(tm.sum()))
    if mask.sum()!=82490:raise ValueError("reference region pixel count differs from B0a")
    if not np.array_equal(np.isfinite(ref["brightness_temperature_k"]),np.isfinite(trial["brightness_temperature_k"])):
        return dict(status="brightness_temperature_mask_mismatch")
    errors={k:float(np.max(np.abs(ref[k][mask].astype("float64")-trial[k][mask].astype("float64")))) for k in keys}
    agrees=all(v<=1e-5 for v in errors.values())
    return dict(status="agrees" if agrees else "numeric_mismatch",pixels=int(mask.sum()),max_abs_error=errors,bitwise_equal=all(np.array_equal(ref[k],trial[k],equal_nan=True) for k in keys))

def crop(paths,platform,date,clock="0600"):
    import numpy as np
    from satpy import Scene
    sc=Scene(reader="ahi_hsd",filenames=[str(x) for x in paths])
    sc.load(["B13"],calibration="brightness_temperature")
    da=sc.crop(ll_bbox=BBOX)["B13"]
    if da.attrs.get("units")!="K" or da.attrs.get("platform_name")!=platform:raise ValueError("unexpected satellite calibration or identity")
    start=da.attrs.get("start_time");end=da.attrs.get("end_time")
    nominal=dt.datetime.strptime(date+clock,"%Y%m%d%H%M")
    if start is None or end is None or not nominal<=start<=end<=nominal+dt.timedelta(minutes=11):raise ValueError("unexpected nominal scan time")
    lon,lat=da.attrs["area"].get_lonlats()
    v=np.asarray(da.values,dtype=float)
    w,s,e,n=BBOX
    mask=np.isfinite(lon)&np.isfinite(lat)&(lon>=w)&(lon<=e)&(lat>=s)&(lat<=n)
    if not mask.any():raise ValueError("empty crop")
    return dict(latitude=np.where(mask,lat,np.nan).astype("float32"),longitude=np.where(mask,lon,np.nan).astype("float32"),brightness_temperature_k=np.where(mask,v,np.nan).astype("float32")),dict(start_time=str(start),end_time=str(end),platform=platform,units="K",area_shape=list(v.shape))

def listing(date,clock="0600"):
    prefix=f"AHI-L1b-FLDK/{date[:4]}/{date[4:6]}/{date[6:8]}/{clock}/"
    attempts=[]
    for bucket in SAT:
        base=f"https://{bucket}.s3.amazonaws.com"
        data=get(base+"/?"+p.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000}),2_000_000)
        rows,truncated=parse_listing(data)
        indexed={int(re.search(r"_S(\d{2})10\.DAT\.bz2$",k)[1]):(k,n) for k,n in rows}
        attempts.append(dict(bucket=bucket,objects=len(rows),truncated=truncated))
        if not truncated and len(rows)==10 and set(indexed)==set(range(1,11)):return bucket,base,indexed,attempts
    raise ValueError("no complete B13 inventory")

def run_case(date,refpath,tmp):
    import numpy as np
    with np.load(refpath,allow_pickle=False) as f:
        ref={k:f[k] for k in ("latitude","longitude","brightness_temperature_k")}
    if ref["latitude"].shape!=(326,258) or np.isfinite(ref["brightness_temperature_k"]).sum()!=82490:
        raise ValueError("unexpected reference crop")
    bucket,base,rows,attempts=listing(date)
    platform="Himawari-8" if bucket.endswith("8") else "Himawari-9"
    paths={}
    full_bytes=sum(n for _,n in rows.values())
    for segment in (5,6):
        key,size=rows[segment]
        if not 0<size<=10_000_000:raise ValueError("invalid segment size")
        data=get(base+"/"+p.quote(key,safe="/"),size)
        if len(data)!=size:raise ValueError("compressed segment size mismatch")
        raw,streams=decompress(data)
        h=header(raw)
        if h["segment"]!=segment or h["satellite"]!=platform or h["columns"]!=5500 or h["lines"]!=550 or h["first_line"]!=1+(segment-1)*550:
            raise ValueError("segment header identity or geometry mismatch")
        path=tmp/Path(key).name.removesuffix(".bz2")
        path.write_bytes(raw);paths[segment]=path
    results=[]
    for selected in CANDIDATES:
        result=dict(segments=list(selected),source_bytes=sum(rows[x][1] for x in selected),full_band_bytes=full_bytes)
        try:
            trial,meta=crop([paths[x] for x in selected],platform,date)
            result.update(compare(ref,trial));result["scan"]=meta
        except Exception as ex:
            result.update(status="failed",error_type=type(ex).__name__,error=str(ex)[:500])
        result["transfer_reduction_fraction"]=1-result["source_bytes"]/full_bytes
        results.append(result)
    return dict(date=date,bucket=bucket,attempts=attempts,results=results)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--reference",type=Path,required=True);ap.add_argument("--out",type=Path,required=True);a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True);cases=[]
    for date in DATES:
        before=used
        try:
            with tempfile.TemporaryDirectory() as tmp:row=run_case(date,a.reference/f"{date}_himawari.npz",Path(tmp))
        except Exception as ex:row=dict(date=date,status="failed",error_type=type(ex).__name__,error=str(ex)[:500],results=[])
        row["actual_transfer_bytes"]=used-before
        cases.append(row);print(json.dumps(row,allow_nan=False),flush=True)
    common=[list(s) for s in CANDIDATES if all(any(x["segments"]==list(s) and x["status"]=="agrees" for x in c["results"]) for c in cases)]
    selected=common[0] if common else None
    report=dict(schema="wawp-phase5r4b2a-segment-equivalence-v1",status="equivalent_sampled_frames" if selected else "not_equivalent",reference_run=48805987213,reference_artifact=16534383136,bbox=BBOX,selected_segments=selected,common_passing_sets=common,actual_transfer_bytes=used,budget_bytes=CAP,cases=cases,notes=["Reference float32 regional outputs from full-disk B0a, no full-band redownload. Exact shape, geolocation and finite masks, maximum absolute difference 1e-5 on stored float32 arrays.","Sampled frames only; before event extraction enforce header/geometry/scan checks and reference regional geolocation mask, report missing frames, never fill with another timestamp. Scan nominal/end times do not prove receipt latency.","No station observations accessed, no production or R2 changes."])
    (a.out/"segment_equivalence.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="cases"}),flush=True)
    if not selected:raise SystemExit(1)
if __name__=="__main__":main()
