"""R2 public-only satellite geometry/calibration validation; no matched case inputs."""
from __future__ import annotations
import argparse,datetime as dt,json,struct,tempfile,urllib.parse as p,warnings
from pathlib import Path
import numpy as np
from pyproj import Geod,Transformer
from satpy import Scene
import dask
import scripts.research_himawari_segments as sat
from scripts.repair_public_himawari_decode import header,decompress,BBOX,DATES
from scripts.probe_public_multiscale_archives import request
CAP=30_000_000
CLOCKS=("0600","0630","0700")
HEIGHTS=(0,8,12,16)
RADII=(25,50,100)
DISTANCE_CAP=150
GEOD=Geod(ellps="WGS84")
used=0
def get(url,limit):
    global used
    if limit>CAP-used:raise ValueError("public response budget exhausted")
    data,_,_=request(url,limit);used+=len(data);return data
sat.get=get
def blocks(raw,h):
    pos=0;out={}
    while pos<h["header_bytes"]:
        n=raw[pos];size=struct.unpack_from("<I" if n==10 else "<H",raw,pos+1)[0]
        if size<3 or pos+size>h["header_bytes"] or n in out:raise ValueError("invalid block chain")
        out[n]=memoryview(raw)[pos:pos+size];pos+=size
    return out
def calibration(b):
    if len(b)<107 or b[0]!=5 or struct.unpack_from("<H",b,1)[0]!=len(b) or struct.unpack_from("<H",b,3)[0]!=13:raise ValueError("invalid B13 calibration block layout")
    wave=struct.unpack_from("<d",b,5)[0]*1e-6
    bits,err,space=struct.unpack_from("<HHH",b,13)
    gain,offset=struct.unpack_from("<dd",b,19)
    c0,c1,c2,_,_,_,c,h,k=struct.unpack_from("<9d",b,35)
    if not np.isfinite([wave,gain,offset,c0,c1,c2,c,h,k]).all():raise ValueError("nonfinite calibration")
    # HSD IR count-to-radiance gain is signed; negative gains are legitimate.
    if not (10e-6<wave<11e-6 and gain!=0 and 1<=bits<=16 and err!=space and 2.99e8<c<3.01e8 and 6.62e-34<h<6.64e-34 and 1.37e-23<k<1.40e-23):raise ValueError(f"invalid IR coefficients: wavelength_m={wave}, gain={gain}, bits={bits}, c={c}, h={h}, k={k}")
    return dict(wave=wave,bits=bits,error_count=err,space_count=space,gain=gain,offset=offset,c0=c0,c1=c1,c2=c2,c=c,h=h,k=k)
def radiance(counts,cal):
    a=np.asarray(counts,float)
    ok=np.isfinite(a)&(a!=cal["error_count"])&(a!=cal["space_count"])&(a>=0)&(a<2**cal["bits"])
    rad=a*cal["gain"]+cal["offset"]
    return rad,ok
def invert(rad,cal):
    rad=np.asarray(rad,float)
    if not np.isfinite(rad).all() or np.any(rad<=0):raise ValueError("invalid radiance in inversion region")
    c,h,k,w=[cal[x] for x in ("c","h","k","wave")]
    with np.errstate(invalid="raise",divide="raise",over="raise"):
        te=(h*c/(k*w))/np.log1p(2*h*c*c/(rad*1e6*w**5))
        bt=cal["c0"]+cal["c1"]*te+cal["c2"]*te**2
    if not np.isfinite(bt).all() or np.any((bt<150)|(bt>350)):raise ValueError("BT range")
    return bt
def mjd(v):
    if not np.isfinite(v) or not 50_000<v<90_000:raise ValueError("invalid HSD MJD")
    return dt.datetime(1858,11,17)+dt.timedelta(days=float(v))
def timing(bs,nominal):
    a,z,created=map(mjd,struct.unpack_from("<ddd",bs[1],46))
    n=struct.unpack_from("<H",bs[9],3)[0]
    if 5+10*n>len(bs[9]):raise ValueError("truncated observation-line metadata")
    entries=[struct.unpack_from("<Hd",bs[9],5+i*10) for i in range(n)]
    ts=[(line,mjd(t)) for line,t in entries]
    if not nominal-dt.timedelta(minutes=2)<=a<=z<=nominal+dt.timedelta(minutes=12):raise ValueError("header scan bounds")
    if any(not 1<=line<=5500 or not nominal-dt.timedelta(minutes=2)<=t<=nominal+dt.timedelta(minutes=12) for line,t in ts):raise ValueError("invalid line metadata")
    own=[(line,t) for line,t in ts if 2751<=line<=3300]
    return dict(header_start_utc=a.isoformat(),header_end_utc=z.isoformat(),file_creation_utc=created.isoformat(),line_entries=n,segment_line_entries=len(own),segment_line_time_min_utc=min(t for _,t in own).isoformat() if own else None,segment_line_time_max_utc=max(t for _,t in own).isoformat() if own else None,segment_line_first=min(line for line,_ in own) if own else None,segment_line_last=max(line for line,_ in own) if own else None,notes="Block 9 sampled line timestamps; not full pixel timing or archive receipt. Nominal full-disk end +20 min remains conservative assumption.")
def area_weights(area,geo):
    # Four inverse-projected pixel corners; WGS84 ellipsoidal polygon areas.
    x,y=area.get_proj_vectors();dx=area.pixel_size_x/2;dy=area.pixel_size_y/2
    xx,yy=np.meshgrid(x,y);transform=Transformer.from_crs(area.crs,"EPSG:4326",always_xy=True)
    corners=[transform.transform(xx[geo]+i*dx,yy[geo]+j*dy) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))]
    lo=np.array([c[0] for c in corners]).T;la=np.array([c[1] for c in corners]).T
    w=np.array([abs(GEOD.polygon_area_perimeter(a,b)[0])/1e6 for a,b in zip(lo,la)])
    if not np.isfinite(w).all() or np.any(w<=0):raise ValueError("pixel area invalid")
    return w
def geometry(lat,lon,sub_lon,station,height):
    lat=np.asarray(lat,float);lon=np.asarray(lon,float)
    # Spherical viewing zenith; geodesic shift toward nominal sub-satellite point.
    psi=np.arccos(np.clip(np.cos(np.deg2rad(lat))*np.cos(np.deg2rad(lon-sub_lon)),-1,1))
    vza=np.arctan2(42164.2*np.sin(psi),42164.2*np.cos(psi)-6371.)
    az,_,_=GEOD.inv(lon,lat,np.full(lon.shape,sub_lon),np.zeros(lon.shape))
    shift=height*1000*np.tan(vza)
    cl,ct,_=GEOD.fwd(lon,lat,az,shift)
    _,_,d=GEOD.inv(np.full(lon.shape,station[1]),np.full(lon.shape,station[0]),cl,ct)
    return d/1000,shift/1000
def weighted_quantile(v,w,q):
    v=np.asarray(v,float);w=np.asarray(w,float)
    if v.ndim!=1 or v.size==0 or v.shape!=w.shape or not np.isfinite(v).all() or not np.isfinite(w).all() or np.any(w<=0) or not 0<=q<=1:raise ValueError("invalid weighted quantile")
    order=np.argsort(v,kind="stable");v=v[order];w=w[order]
    return float(v[min(np.searchsorted(np.cumsum(w),q*w.sum(),side="left"),len(v)-1)])
def metrics(v,w,d):
    out={}
    for radius in RADII:
        m=d<=radius
        if m.sum()<100:raise ValueError("station disk insufficient pixels")
        a=v[m];b=w[m]
        out[str(radius)]=dict(pixels=int(m.sum()),native_pixel_area_km2=float(b.sum()),mean_K=float(np.average(a,weights=b)),p10_K=weighted_quantile(a,b,.1),p25_K=weighted_quantile(a,b,.25),min_K=float(a.min()),unweighted_p10_K=float(np.percentile(a,10)),cold_fraction_235K=float(b[a<235].sum()/b.sum()),cold_fraction_210K=float(b[a<210].sum()/b.sum()),cold_fraction_255K=float(b[a<255].sum()/b.sum()))
    for limit in (235,210):
        cold=d[v<limit];nearest=float(cold.min()) if cold.size else None
        out["nearest_"+str(limit)]=dict(distance_km=min(nearest,DISTANCE_CAP) if nearest is not None else DISTANCE_CAP,right_censored=nearest is None or nearest>DISTANCE_CAP)
    return out
def coverage_margin(station):
    lat,lon=station;west,south,east,north=BBOX
    # Conservative nearest geographic bounding-box edge, not polygon footprint.
    lats=np.linspace(south,north,1201);lons=np.linspace(west,east,1001)
    edges=[(np.full(lats.shape,west),lats),(np.full(lats.shape,east),lats),(lons,np.full(lons.shape,south)),(lons,np.full(lons.shape,north))]
    distances=[]
    for x,y in edges:
        _,_,d=GEOD.inv(np.full(x.shape,lon),np.full(y.shape,lat),x,y);distances.append(float(d.min()/1000))
    return min(distances)
def frame(date,clock,station,refpath):
    nominal=dt.datetime.strptime(date+clock,"%Y%m%d%H%M")
    bucket,base,rows,_=sat.listing(date,clock)
    platform="Himawari-8" if bucket.endswith("8") else "Himawari-9"
    key,size=rows[6]
    if not 0<size<=10_000_000:raise ValueError("segment size")
    data=get(base+"/"+p.quote(key,safe="/"),size)
    if len(data)!=size:raise ValueError("segment size mismatch")
    raw,streams=decompress(data);h=header(raw)
    if (h["satellite"],h["segment"],h["columns"],h["lines"],h["first_line"])!=(platform,6,5500,550,2751):raise ValueError("segment identity")
    bs=blocks(raw,h);cal=calibration(bs[5]);times=timing(bs,nominal);sub_lon=struct.unpack_from("<d",bs[3],3)[0]
    if not 140<sub_lon<141:raise ValueError("unexpected nominal SSP longitude")
    raw_counts=np.frombuffer(raw,dtype="<u2",offset=h["header_bytes"]).reshape(550,5500)
    rr,rok=radiance(raw_counts,cal)
    full_invalid=int((~rok).sum());full_nonpositive=int((rok&(rr<=0)).sum())
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/Path(key).name.removesuffix(".bz2");path.write_bytes(raw)
        with dask.config.set(scheduler="single-threaded"):
            sc=Scene(reader="ahi_hsd",filenames=[str(path)])
            sc.load(["B13"],calibration="counts")
            da=sc.crop(ll_bbox=BBOX)["B13"]
            area=da.attrs["area"];lon,lat=area.get_lonlats()
            w,s,e,n=BBOX
            geo=np.isfinite(lat)&np.isfinite(lon)&(lat>=s)&(lat<=n)&(lon>=w)&(lon<=e)
            counts=np.asarray(da.values,float)[geo]
            rad,ok=radiance(counts,cal)
            if geo.sum()!=82490 or not ok.all() or not np.isfinite(rad).all() or (rad<=0).any():raise ValueError("invalid counts/radiance in regional ROI")
            with warnings.catch_warnings(record=True) as local_warn:
                warnings.simplefilter("always")
                bt=invert(rad,cal)
            with warnings.catch_warnings(record=True) as native_warn:
                warnings.simplefilter("always")
                native,scan=sat.crop([path],platform,date,clock)
    if not np.array_equal(native["latitude"],np.where(geo,lat,np.nan).astype("float32"),equal_nan=True) or not np.array_equal(native["longitude"],np.where(geo,lon,np.nan).astype("float32"),equal_nan=True):raise ValueError("native vs counts geometry")
    if not np.isfinite(native["brightness_temperature_k"][geo]).all():raise ValueError("native BT missing")
    error=float(np.max(np.abs(bt-native["brightness_temperature_k"][geo])))
    if error>0.001:raise ValueError("manual cropped calibration differs from Satpy >0.001 K")
    if clock=="0600":
        with np.load(refpath,allow_pickle=False) as f:
            if sat.compare({k:f[k] for k in f.files},native)["status"]!="agrees":raise ValueError("original full-disk reference mismatch")
    # All frames must match established regional geometry, even if archived platform differs.
    with np.load(refpath,allow_pickle=False) as f:
        for k in ("latitude","longitude"):
            if not np.array_equal(f[k],native[k],equal_nan=True):raise ValueError("reference geometry changed")
    weights=area_weights(area,geo);lat=lat[geo];lon=lon[geo]
    margin=coverage_margin(station);results={}
    for height in HEIGHTS:
        d,shift=geometry(lat,lon,sub_lon,station,height)
        if margin<DISTANCE_CAP+float(shift.max())+5:raise ValueError("search domain boundary too close")
        results[str(height)]=dict(max_shift_km=float(shift.max()),diagnostics=metrics(bt,weights,d))
    # Native sample-center membership; compare against expected disk area with
    # tolerance for raster edge and approximate parallax sensitivity mapping.
    for height,rrr in results.items():
        for radius in RADII:
            a=rrr["diagnostics"][str(radius)]["native_pixel_area_km2"]
            if not .85<=a/(np.pi*radius**2)<=1.15:raise ValueError("station disk area support outside tolerance")
    return dict(date=date,clock=clock,platform=platform,status="validated",segment=6,compressed_bytes=size,bzip2_streams=streams,nominal_scan=scan,hsd_timing=times,sub_lon=sub_lon,calibration_gain=cal["gain"],calibration_offset=cal["offset"],calibration_wavelength_um=cal["wave"]*1e6,calibration_valid_bits=cal["bits"],regional_pixels=int(geo.sum()),regional_invalid_count_pixels=0,regional_nonpositive_radiances=0,whole_segment_invalid_counts=full_invalid,whole_segment_nonpositive_valid_counts=full_nonpositive,manual_bt_max_error_K=error,cropped_inversion_warnings=[str(x.message)[:200] for x in local_warn],native_log_warnings=sum("invalid value encountered in log" in str(x.message) for x in native_warn),pixel_area_km2=dict(min=float(weights.min()),max=float(weights.max()),mean=float(weights.mean())),boundary_distance_km=margin,height_scenarios=results)
def reuse_single(report):
    """Validate prior R2a aggregate contract before avoiding duplicate retrieval."""
    if (report.get("schema"),report.get("status"),report.get("validation_scope"),report.get("planned_frames"),report.get("validated_frames"))!=("wawp-phase5r4b2r2-satellite-method-v1","single_frame_repair_pass","single_public_reference",1,1):
        raise ValueError("prior single-frame report contract")
    if tuple(report.get("bbox",[]))!=BBOX or report.get("transfer_bytes")!=3098191 or len(report.get("results",[]))!=1 or report.get("station_basis")!="official airport reference, AWOS surveyed position unverified":
        raise ValueError("prior reference or transfer mismatch")
    x=report["results"][0]
    if (x.get("date"),x.get("clock"),x.get("platform"),x.get("status"),x.get("segment"),x.get("regional_pixels"),x.get("regional_invalid_count_pixels"),x.get("regional_nonpositive_radiances"))!=("20260415","0600","Himawari-9","validated",6,82490,0,0):
        raise ValueError("prior frame identity or quality mismatch")
    if x.get("cropped_inversion_warnings")!=[] or not 0<=x.get("manual_bt_max_error_K",float("inf"))<=.001 or x.get("transfer_bytes")!=report["transfer_bytes"]:
        raise ValueError("prior calibration quality mismatch")
    if set(x["height_scenarios"])!={str(h) for h in HEIGHTS}:
        raise ValueError("prior height scenario mismatch")
    for h in HEIGHTS:
        v=x["height_scenarios"][str(h)]["diagnostics"]
        for rad in RADII:
            d=v[str(rad)]
            if not 150<=d["p10_K"]<=350 or d["pixels"]<100 or not .85<=d["native_pixel_area_km2"]/(np.pi*rad**2)<=1.15:
                raise ValueError("prior disk coverage mismatch")
    return dict(x,reused_from_run=48925141365,reused_from_artifact=16595760727)

def main():
    p=argparse.ArgumentParser()
    for k in ("reference","metadata","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--single-frame",action="store_true",help="R2a repair gate: only H9 reference 20260415 0600")
    p.add_argument("--reuse-single",type=Path,help="Reuse verified R2a aggregate instead of downloading H9 0600 again")
    a=p.parse_args();meta=json.loads(a.metadata.read_text());arp=meta["airport_reference"];station=(arp["latitude_deg"],arp["longitude_deg"])
    results=[]
    planned=[("20260415","0600")] if a.single_frame else [(date,clock) for date in DATES for clock in CLOCKS]
    global CAP
    if a.single_frame and a.reuse_single:raise ValueError("conflicting validation modes")
    if a.single_frame:CAP=5_000_000
    if a.reuse_single:
        if station!=(-4.344988888888889,121.522175):raise ValueError("airport reference changed since R2a")
        CAP=23_000_000
        reused=reuse_single(json.loads(a.reuse_single.read_text()))
        results.append(reused)
        planned=[p for p in planned if p!=(reused["date"],reused["clock"])]
        print(json.dumps(dict(reused_frame=True,source_run=48925141365,source_artifact=16595760727,avoided_transfer_bytes=reused["transfer_bytes"])),flush=True)
    for date,clock in planned:
            before=used
            try:
                x=frame(date,clock,station,a.reference/f"{date}_himawari.npz")
            except Exception as ex:x=dict(date=date,clock=clock,status="failed",error_type=type(ex).__name__,error=str(ex)[:400])
            x["transfer_bytes"]=used-before;results.append(x)
            print(json.dumps({k:v for k,v in x.items() if k!="height_scenarios"},allow_nan=False),flush=True)
    trajectories=[]
    for date in (() if a.single_frame else DATES):
        a0=next(x for x in results if x["date"]==date and x["clock"]=="0600")
        a1=next(x for x in results if x["date"]==date and x["clock"]=="0700")
        if a0["status"]==a1["status"]=="validated":
            trajectories.append(dict(date=date,delta_p10_50km_K={str(h):a1["height_scenarios"][str(h)]["diagnostics"]["50"]["p10_K"]-a0["height_scenarios"][str(h)]["diagnostics"]["50"]["p10_K"] for h in HEIGHTS}))
    results.sort(key=lambda x:(x["date"],x["clock"]))
    expected_count=1 if a.single_frame else 6
    status=("single_frame_repair_pass" if a.single_frame else "technical_pass") if len(results)==expected_count and all(x["status"]=="validated" and not x["cropped_inversion_warnings"] for x in results) else "incomplete"
    report=dict(schema="wawp-phase5r4b2r2-satellite-method-v1",status=status,station_basis="official airport reference, AWOS surveyed position unverified",bbox=BBOX,planned_frames=expected_count,new_frames_planned=len(planned),reused_frames=int(bool(a.reuse_single)),reused_transfer_bytes=sum(x["transfer_bytes"] for x in results if "reused_from_run" in x),validation_scope="single_public_reference" if a.single_frame else "six_public_frames",validated_frames=sum(x["status"]=="validated" for x in results),transfer_bytes=used,total_combined_public_transfer_bytes=used+sum(x["transfer_bytes"] for x in results if "reused_from_run" in x),budget_bytes=CAP,results=results,within_case_60min_public_examples=trajectories,notes=["Single public reference for parser repair, or two dates with three frames each for full validation. R2b reuses R2a aggregate without redecoding that frame; transfer_bytes refers to this run only. No rainfall labels or private archive. Native counts cropped before independent header-coefficient Planck inversion; compare Satpy BT. Whole-segment invalid counts do not prove precise source of native warnings.","WGS84 native pixel quadrilateral areas; height scenarios shift apparent pixel centers toward nominal SSP using spherical viewing geometry, not retrieved cloud heights; weights remain native footprints, not exact cloud-height area Jacobians.","150 km nearest-cold search right-censored; station disks 25/50/100 km; no 200km clipped search. Regional geometry invariant and boundary margin checked, not universal archive proof.","Block9 sampled times, not receipt timestamps. Fixed public examples demonstrate within-case statistic only, no rainfall association. No external matched case data, station observation, production or R2 changes."])
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True);(out/"satellite_method.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="results"},allow_nan=False),flush=True)
    if status not in ("technical_pass","single_frame_repair_pass"):raise SystemExit(1)
if __name__=="__main__":main()
