"""5R4B0: two fixed dates, numerical decode only. No station inputs."""
from __future__ import annotations
import argparse, bz2, json, re, tempfile, urllib.parse as p
from pathlib import Path
import numpy as np
import eccodes as ec
from satpy import Scene
from scripts.probe_public_multiscale_archives import GFS,SAT,FIELDS,request,parse_index,parse_listing

DATES=("20251015","20260415")
BBOX=(119.,-6.,124.,0.)
CAP=140_000_000
used=0
def get(url,limit,byte_range=None):
    global used
    remaining=CAP-used
    if remaining<=0: raise ValueError("transfer budget exhausted")
    data,headers,status=request(url,min(limit,remaining),byte_range)
    used+=len(data)
    return data,headers,status

def stats(v):
    v=np.asarray(v,dtype=float)
    f=v[np.isfinite(v)]
    if not f.size: raise ValueError("no finite regional data")
    return dict(shape=list(v.shape),finite=int(f.size),total=int(v.size),minimum=float(f.min()),maximum=float(f.max()),mean=float(f.mean()))

def gfs(date,out):
    stem=f"{GFS}/gfs.{date}/00/atmos/gfs.t00z.pgrb2.0p25.f006"
    raw,_,_=get(stem+".idx",2_000_000)
    rows=parse_index(raw)
    arrays={};meta={}
    w,s,e,n=BBOX
    for var,lev in FIELDS:
        matches=[i for i,x in enumerate(rows) if x[1:3]==(var,lev)]
        if len(matches)!=1 or matches[0]+1==len(rows): raise ValueError(f"ambiguous field {var} {lev}")
        i=matches[0]; start=rows[i][0]; end=rows[i+1][0]-1; size=end-start+1
        if not 16<size<=4_000_000: raise ValueError("invalid message size")
        payload,headers,status=get(stem,size,f"bytes={start}-{end}")
        cr={k.lower():v for k,v in headers.items()}.get("content-range","")
        if status!=206 or not cr.startswith(f"bytes {start}-{end}/") or len(payload)!=size or payload[:4]!=b"GRIB" or payload[-4:]!=b"7777" or int.from_bytes(payload[8:16],"big")!=size:
            raise ValueError("incomplete GRIB range")
        gid=ec.codes_new_from_message(payload)
        try:
            if int(ec.codes_get(gid,"dataDate"))!=int(date) or int(ec.codes_get(gid,"dataTime"))!=0 or int(ec.codes_get(gid,"validityDate"))!=int(date) or int(ec.codes_get(gid,"validityTime"))!=600:
                raise ValueError("unexpected forecast clock")
            if ec.codes_get(gid,"gridType")!="regular_ll" or abs(float(ec.codes_get(gid,"iDirectionIncrementInDegrees"))-.25)>1e-6 or abs(float(ec.codes_get(gid,"jDirectionIncrementInDegrees"))-.25)>1e-6:
                raise ValueError("unexpected grid")
            lat=ec.codes_get_array(gid,"latitudes");lon=ec.codes_get_array(gid,"longitudes")
            lon=(lon+180)%360-180
            mask=(lat>=s)&(lat<=n)&(lon>=w)&(lon<=e)
            v=np.asarray(ec.codes_get_values(gid),dtype=float)[mask]
            if ec.codes_get(gid,"bitmapPresent"): v[v==float(ec.codes_get(gid,"missingValue"))]=np.nan
            key=var+"_"+lev.replace(" ","_").replace("(","").replace(")","")
            if "latitude" not in arrays:
                arrays["latitude"]=lat[mask];arrays["longitude"]=lon[mask]
            elif not (np.array_equal(arrays["latitude"],lat[mask]) and np.array_equal(arrays["longitude"],lon[mask])):
                raise ValueError("inconsistent regional grid order")
            if v.size!=525: raise ValueError("unexpected regional point count")
            arrays[key]=v.astype("float32")
            meta[key]=dict(stats(v),units=str(ec.codes_get(gid,"units")),shortName=str(ec.codes_get(gid,"shortName")),typeOfLevel=str(ec.codes_get(gid,"typeOfLevel")),level=ec.codes_get(gid,"level"),source_bytes=size,source_range=cr,inventory=rows[i][3])
        finally: ec.codes_release(gid)
    np.savez_compressed(out,**arrays)
    return dict(date=date,cycle_utc="00",valid_utc="0600",lead_h=6,fields=meta,output_bytes=out.stat().st_size)

def satellite(date,out,tmp):
    prefix=f"AHI-L1b-FLDK/{date[:4]}/{date[4:6]}/{date[6:8]}/0600/"
    attempts=[]
    for bucket in SAT:
        base=f"https://{bucket}.s3.amazonaws.com"
        raw,_,_=get(base+"/?"+p.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000}),2_000_000)
        rows,truncated=parse_listing(raw)
        segments={re.search(r"_S(\d{4})\.DAT\.bz2$",k)[1] for k,_ in rows}
        attempts.append(dict(bucket=bucket,count=len(rows),truncated=truncated))
        if not truncated and len(rows)==10 and segments=={f"{i:02d}10" for i in range(1,11)}: break
    else: raise ValueError("no complete satellite frame")
    paths=[]
    for key,size in sorted(rows):
        if not 0<size<=10_000_000: raise ValueError("invalid segment size")
        data,_,_=get(base+"/"+p.quote(key,safe="/"),size)
        if len(data)!=size or not data.startswith(b"BZh"): raise ValueError("incomplete segment")
        d=bz2.BZ2Decompressor()
        decoded=d.decompress(data,max_length=16_000_001)
        if len(decoded)>16_000_000 or not d.eof or d.unused_data: raise ValueError("invalid decompressed segment")
        path=tmp/Path(key).name.removesuffix(".bz2")
        path.write_bytes(decoded);paths.append(str(path))
    scene=Scene(reader="ahi_hsd",filenames=paths)
    scene.load(["B13"],calibration="brightness_temperature")
    cropped=scene.crop(ll_bbox=BBOX)
    da=cropped["B13"]
    if da.attrs.get("units")!="K": raise ValueError("unexpected satellite units")
    area=da.attrs["area"]
    lon,lat=area.get_lonlats()
    v=np.asarray(da.values,dtype=float)
    w,s,e,n=BBOX
    mask=np.isfinite(lon)&np.isfinite(lat)&(lon>=w)&(lon<=e)&(lat>=s)&(lat<=n)
    if mask.sum()<1000: raise ValueError("insufficient geolocated samples")
    v=np.where(mask,v,np.nan)
    summary=stats(v)
    if summary["minimum"]<150 or summary["maximum"]>350: raise ValueError("unexpected brightness temperature")
    np.savez_compressed(out,latitude=np.where(mask,lat,np.nan).astype("float32"),longitude=np.where(mask,lon,np.nan).astype("float32"),brightness_temperature_k=v.astype("float32"))
    return dict(date=date,nominal_utc="0600",bucket=bucket,attempts=attempts,segments=len(paths),source_bytes=sum(size for _,size in rows),units="K",start_time=str(da.attrs.get("start_time")),end_time=str(da.attrs.get("end_time")),brightness_temperature=summary,output_bytes=out.stat().st_size)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    results=[]
    for date in DATES:
        for kind,fn in (("gfs",gfs),("himawari",satellite)):
            path=a.out/f"{date}_{kind}.npz"; before=used
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    val=fn(date,path) if kind=="gfs" else fn(date,path,Path(tmp))
                row=dict(source=kind,date=date,status="decoded",**{"result":val})
            except Exception as ex:
                path.unlink(missing_ok=True)
                row=dict(source=kind,date=date,status="failed",error_type=type(ex).__name__,error=str(ex)[:500])
            row["transfer_bytes"]=used-before
            results.append(row);print(json.dumps(row,allow_nan=False),flush=True)
    report=dict(schema="wawp-phase5r4b0-decode-v1",status="decoded" if all(x["status"]=="decoded" for x in results) else "incomplete",bbox=BBOX,transfer_bytes=used,budget_bytes=CAP,results=results,notes="Fixed dates; technical decoding only. No forecast skill, event attribution, receipt latency, or continuous coverage claims.")
    (a.out/"decode.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="results"}),flush=True)
    if report["status"]!="decoded": raise SystemExit(1)
if __name__=="__main__":main()
