"""5R4B0a: targeted satellite-only repair. Fixed dates; no station data."""
from __future__ import annotations
import argparse,bz2,json,re,struct,tempfile,urllib.parse as p
from pathlib import Path
from scripts.probe_public_multiscale_archives import SAT,request,parse_listing

DATES=("20251015","20260415")
BBOX=(119.,-6.,124.,0.)
CAP=65_000_000
MAX_RAW=64_000_000
OLD_CAP=16_000_000
used=0

def get(url,limit):
    global used
    remaining=CAP-used
    if remaining<=0: raise ValueError("transfer budget exhausted")
    data,h,status=request(url,min(limit,remaining))
    used+=len(data)
    return data

def decompress(data,cap=MAX_RAW):
    """Bound cumulative output; validate all streams, never ignore trailing junk."""
    output=bytearray(); streams=0; rest=data
    while rest:
        if not rest.startswith(b"BZh"): raise ValueError(f"non-bzip2 trailing data after {streams} stream(s): {len(rest)} bytes")
        streams+=1
        if streams>32: raise ValueError("excessive bzip2 stream count")
        d=bz2.BZ2Decompressor()
        piece=d.decompress(rest,max_length=cap-len(output)+1)
        output.extend(piece)
        if len(output)>cap: raise ValueError(f"decompressed output exceeds {cap} bytes")
        if not d.eof: raise ValueError(f"truncated or incomplete bzip2 stream {streams}; decoded {len(output)} bytes")
        rest=d.unused_data
    if not streams: raise ValueError("empty compressed object")
    return output,streams

def header(raw):
    """HSD blocks 1/2/5/7: validate lengths, identity and uncompressed raster."""
    if len(raw)<80 or raw[0]!=1: raise ValueError("not HSD basic information block")
    if raw[5]!=0: raise ValueError(f"unsupported byte-order flag {raw[5]}")
    u16=lambda o:struct.unpack_from("<H",raw,o)[0]
    u32=lambda o:struct.unpack_from("<I",raw,o)[0]
    blocks=u16(3); hlen=u32(70); dlen=u32(74)
    if not 1<=blocks<=32 or not 80<=hlen<=min(len(raw),2_000_000): raise ValueError(f"invalid HSD header size/count {hlen}/{blocks}")
    if hlen+dlen!=len(raw): raise ValueError(f"HSD declared total {hlen+dlen} != actual {len(raw)}")
    pos=0; offsets={}
    for _ in range(blocks):
        if pos+3>hlen: raise ValueError("truncated HSD block prefix")
        n=raw[pos]
        # Block 10 (error information) uniquely uses a four-byte block length.
        size=u32(pos+1) if n==10 else u16(pos+1)
        if size<3 or pos+size>hlen or n in offsets: raise ValueError(f"invalid HSD block {n} at {pos}, length {size}")
        offsets[n]=pos;pos+=size
    if pos!=hlen or not {1,2,5,7}.issubset(offsets): raise ValueError(f"HSD block chain mismatch: {pos}/{hlen}, blocks {list(offsets)}")
    p2=offsets[2];p5=offsets[5];p7=offsets[7]
    bits,cols,lines=struct.unpack_from("<HHH",raw,p2+3)
    compression=raw[p2+9];band=u16(p5+3)
    segments,segment,first_line=struct.unpack_from("<BBH",raw,p7+3)
    satellite=bytes(raw[6:22]).decode("ascii",errors="replace").strip(" \x00")
    if band!=13 or bits!=16 or compression!=0 or cols<=0 or lines<=0 or cols*lines*2!=dlen:
        raise ValueError(f"unexpected HSD raster: band={band}, bits={bits}, dims={cols}x{lines}, compression={compression}, bytes={dlen}")
    if segments!=10 or not 1<=segment<=10: raise ValueError("unexpected HSD segment identity")
    return dict(header_bytes=hlen,data_bytes=dlen,columns=cols,lines=lines,band=band,segment=segment,segments=segments,first_line=first_line,satellite=satellite)

def satellite(date,out,tmp,diagnostics):
    import numpy as np
    from satpy import Scene
    prefix=f"AHI-L1b-FLDK/{date[:4]}/{date[4:6]}/{date[6:8]}/0600/"
    attempts=[]
    for bucket in SAT:
        base=f"https://{bucket}.s3.amazonaws.com"
        raw=get(base+"/?"+p.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000}),2_000_000)
        rows,truncated=parse_listing(raw)
        segments={re.search(r"_S(\d{4})\.DAT\.bz2$",k)[1] for k,_ in rows}
        attempts.append(dict(bucket=bucket,count=len(rows),truncated=truncated))
        if not truncated and len(rows)==10 and segments=={f"{i:02d}10" for i in range(1,11)}: break
    else: raise ValueError("no complete satellite frame")
    paths=[]; native_paths=[]
    for key,size in sorted(rows):
        if not 0<size<=10_000_000: raise ValueError("invalid compressed segment size")
        row=dict(date=date,bucket=bucket,key=key,listed_bytes=size)
        diagnostics.append(row)
        try:
            data=get(base+"/"+p.quote(key,safe="/"),size)
            if len(data)!=size: raise ValueError(f"compressed length mismatch: {len(data)}/{size}")
            old=bz2.BZ2Decompressor()
            previous=old.decompress(data,max_length=OLD_CAP+1)
            row["previous_check"]=dict(decoded_bytes=len(previous),eof=old.eof,trailing_bytes=len(old.unused_data),over_limit=len(previous)>OLD_CAP)
            del previous,old
            decoded,streams=decompress(data)
            row.update(decoded_bytes=len(decoded),bzip2_streams=streams)
            row["header"]=header(decoded)
            expected=int(re.search(r"_S(\d{2})10\.DAT\.bz2$",key)[1])
            if row["header"]["segment"]!=expected: raise ValueError("filename/header segment mismatch")
            path=tmp/Path(key).name.removesuffix(".bz2")
            path.write_bytes(decoded);paths.append(str(path))
            native=tmp/Path(key).name
            native.write_bytes(data);native_paths.append(str(native))
            row["status"]="validated"
        except Exception as ex:
            row.update(status="failed",error_type=type(ex).__name__,error=str(ex)[:500])
            raise
        finally:
            print(json.dumps({"segment":row},allow_nan=False),flush=True)
    headers=[x["header"] for x in diagnostics]
    if len({(x["satellite"],x["columns"],x["lines"]) for x in headers})!=1 or any(x["first_line"]!=1+(x["segment"]-1)*x["lines"] for x in headers):
        raise ValueError("inconsistent segment geometry")
    def crop(files):
        scene=Scene(reader="ahi_hsd",filenames=files)
        scene.load(["B13"],calibration="brightness_temperature")
        da=scene.crop(ll_bbox=BBOX)["B13"]
        if da.attrs.get("units")!="K": raise ValueError("unexpected satellite units")
        lon,lat=da.attrs["area"].get_lonlats()
        v=np.asarray(da.values,dtype=float)
        w,s,e,n=BBOX
        mask=np.isfinite(lon)&np.isfinite(lat)&(lon>=w)&(lon<=e)&(lat>=s)&(lat<=n)
        if mask.sum()<1000: raise ValueError("insufficient geolocated samples")
        v=np.where(mask,v,np.nan);f=v[np.isfinite(v)]
        if f.size<0.95*mask.sum() or f.min()<150 or f.max()>350: raise ValueError("insufficient finite pixels or implausible brightness temperature")
        return v,lon,lat,mask,dict(start_time=str(da.attrs.get("start_time")),end_time=str(da.attrs.get("end_time")),platform=str(da.attrs.get("platform_name")),shape=list(v.shape),finite=int(f.size),inside=int(mask.sum()),min=float(f.min()),max=float(f.max()),mean=float(f.mean()))
    v,lon,lat,mask,summary=crop(paths)
    # Compare the native .bz2 path on the same already downloaded bytes.
    native_result={}
    try:
        nv,nlon,nlat,nmask,_=crop(native_paths)
        same=(v.shape==nv.shape and np.array_equal(mask,nmask) and np.allclose(lon,nlon,equal_nan=True) and np.allclose(lat,nlat,equal_nan=True) and np.allclose(v,nv,rtol=0,atol=1e-5,equal_nan=True))
        native_result={"status":"agrees" if same else "mismatch"}
        if not same: raise ValueError("native versus explicit decoder mismatch")
    except Exception as ex:
        native_result.update(error_type=type(ex).__name__,error=str(ex)[:500])
        native_result.setdefault("status","failed")
    if native_result["status"]=="mismatch": raise ValueError("native versus explicit decoder mismatch")
    np.savez_compressed(out,latitude=np.where(mask,lat,np.nan).astype("float32"),longitude=np.where(mask,lon,np.nan).astype("float32"),brightness_temperature_k=v.astype("float32"))
    return dict(bucket=bucket,attempts=attempts,segments=len(paths),source_bytes=sum(size for _,size in rows),units="K",brightness_temperature=summary,native_bz2_comparison=native_result,output_bytes=out.stat().st_size)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True);results=[]
    for date in DATES:
        path=a.out/f"{date}_himawari.npz";before=used;diagnostics=[]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                val=satellite(date,path,Path(tmp),diagnostics)
            row=dict(date=date,status="decoded",result=val)
        except Exception as ex:
            path.unlink(missing_ok=True)
            row=dict(date=date,status="failed",error_type=type(ex).__name__,error=str(ex)[:500])
        row.update(transfer_bytes=used-before,segment_diagnostics=diagnostics)
        results.append(row);print(json.dumps({"case":{k:v for k,v in row.items() if k!="segment_diagnostics"}},allow_nan=False),flush=True)
    report=dict(schema="wawp-phase5r4b0a-satellite-v1",status="decoded" if all(x["status"]=="decoded" for x in results) else "incomplete",bbox=BBOX,transfer_bytes=used,budget_bytes=CAP,results=results)
    (a.out/"satellite_repair.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="results"}),flush=True)
    if report["status"]!="decoded": raise SystemExit(1)
if __name__=="__main__":main()
