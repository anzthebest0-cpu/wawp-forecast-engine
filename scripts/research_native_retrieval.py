"""R4b-P3 native transport integration: public reference CLI only, no private cohort runner."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,json,math,re,struct,tempfile,urllib.parse as p,warnings
from pathlib import Path
import numpy as np
import eccodes as ec
import dask
from satpy import Scene
from scripts.research_public_feature_adapter import FIELDS,normalize_unit,ranges
from scripts.research_spherical_ops import canonical
from scripts.probe_public_multiscale_archives import GFS,SAT,request,parse_index,parse_listing
from scripts.research_integrated_features import ARP,PROTOCOL_SHA,_coastal_calculations
from scripts.research_historical_extraction import OFFSETS,PRE,M,H,cycle,Budget,SAT_DISK_FIELDS
import scripts.research_satellite_method as sat
from scripts.research_satellite_method import blocks,calibration,timing,radiance,invert,area_weights,geometry,metrics,coverage_margin,GEOD,HEIGHTS,RADII,DISTANCE_CAP
from scripts.repair_public_himawari_decode import header,decompress,BBOX
import scripts.research_himawari_segments as segments
PUBLIC_DATES=("20251015","20260415")
ANCHORS=tuple(dt.datetime.strptime(d+"0700","%Y%m%d%H%M") for d in PUBLIC_DATES)
CAP=180_000_000
def public_anchor(t):
    if t not in ANCHORS:raise ValueError("non-reference anchor disabled")
def fetch(budget,url,limit,byte_range=None):
    budget.reserve(limit+1) # request reads at most limit+1
    data,h,status=request(url,limit,byte_range)
    budget.receive(limit+1,len(data))
    return data,h,status
def decode_grib(data,key,initial,valid):
    var,lev,params,standard=FIELDS[key]
    gid=ec.codes_new_from_message(data)
    try:
        if tuple(int(ec.codes_get(gid,k)) for k in ("discipline","parameterCategory","parameterNumber"))!=params:raise ValueError("GRIB parameter identity "+key)
        if tuple(int(ec.codes_get(gid,k)) for k in ("dataDate","dataTime","validityDate","validityTime"))!=(int(initial.strftime('%Y%m%d')),initial.hour*100,int(valid.strftime('%Y%m%d')),valid.hour*100):raise ValueError("GRIB clock "+key)
        typ=str(ec.codes_get(gid,"typeOfLevel"));level=int(ec.codes_get(gid,"level"))
        if lev=="surface":
            if typ!="surface":raise ValueError("GRIB surface identity")
        elif typ!="isobaricInhPa" or level!=int(lev.split()[0]):raise ValueError("GRIB pressure level "+key)
        unit=str(ec.codes_get(gid,"units"));normalize_unit(key,unit)
        if ec.codes_get(gid,"gridType")!="regular_ll" or any(abs(float(ec.codes_get(gid,k))-.25)>1e-6 for k in ("iDirectionIncrementInDegrees","jDirectionIncrementInDegrees")):raise ValueError("GRIB grid")
        la=ec.codes_get_array(gid,"latitudes");lo=(ec.codes_get_array(gid,"longitudes")+180)%360-180
        w,s,e,n=sat.BBOX;m=(la>=s)&(la<=n)&(lo>=w)&(lo<=e)
        v=np.asarray(ec.codes_get_values(gid),float)[m]
        if ec.codes_get(gid,"bitmapPresent"):v[v==float(ec.codes_get(gid,"missingValue"))]=np.nan
        yy,xx,a=canonical(la[m],lo[m],v)
        if a.shape!=(25,21) or not np.array_equal(yy,np.arange(-6,.01,.25)) or not np.array_equal(xx,np.arange(119,124.01,.25)):raise ValueError("GRIB regional coverage")
        f=a[np.isfinite(a)]
        if f.size==0:raise ValueError("no finite GRIB values")
        if key.startswith("omega") and np.any(np.abs(f)>100):raise ValueError("omega physical screening")
        return yy,xx,a,dict(inventory=var+" "+lev,unit=unit,normalized_unit=standard,short_name=str(ec.codes_get(gid,"shortName")),type_of_level=typ,level=level,finite=int(f.size),min=float(f.min()),max=float(f.max()))
    finally:ec.codes_release(gid)

def native_gfs(t,budget):
    public_anchor(t)
    c,lead=cycle(t);date=c.strftime("%Y%m%d");clock=c.strftime("%H")
    stem=f"{GFS}/gfs.{date}/{clock}/atmos/gfs.t{clock}z.pgrb2.0p25.f{lead:03d}"
    rows=parse_index(fetch(budget,stem+".idx",200_000)[0]);plan=ranges(rows)
    if sum(z-a+2 for a,z in plan.values())>budget.cap-budget.reserved:raise ValueError("planned GFS budget")
    fields={};meta={}
    for key,(a,z) in plan.items():
        size=z-a+1;data,h,status=fetch(budget,stem,size,f"bytes={a}-{z}")
        cr={k.lower():v for k,v in h.items()}.get("content-range","")
        if status!=206 or not cr.startswith(f"bytes {a}-{z}/") or len(data)!=size or data[:4]!=b"GRIB" or data[-4:]!=b"7777" or int.from_bytes(data[8:16],"big")!=size:raise ValueError("invalid GRIB response")
        yy,xx,v,details=decode_grib(data,key,c,t);fields[key]=v;meta[key]=dict(details,source_bytes=size)
    return dict(lat=yy,lon=xx,lead_h=lead,fields=fields,units={k:x[3] for k,x in FIELDS.items()}),meta
def listing(nominal,budget):
    date,clock=nominal.strftime("%Y%m%d"),nominal.strftime("%H%M")
    prefix=f"AHI-L1b-FLDK/{date[:4]}/{date[4:6]}/{date[6:8]}/{clock}/"
    for bucket in SAT:
        base=f"https://{bucket}.s3.amazonaws.com"
        raw,_,_=fetch(budget,base+"/?"+p.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000}),200_000)
        rows,truncated=parse_listing(raw)
        indexed={int(re.search(r"_S(\d{2})10\.DAT\.bz2$",k)[1]):(k,n) for k,n in rows}
        if not truncated and len(rows)==10 and set(indexed)==set(range(1,11)):
            key,size=indexed[6]
            if not 0<size<=10_000_000:raise ValueError("segment size")
            return base,key,size,"Himawari-8" if bucket.endswith("8") else "Himawari-9"
    raise ValueError("no complete B13 inventory")
def offsets(station):
    for radius in (100,250,500,1000):
        for az in range(0,360,45):
            lo,la,_=GEOD.fwd(station[1],station[0],az,radius)
            yield radius,az,(la,lo)
def coordinate_sensitivity(bt,weights,la,lo,sub_lon,station,baseline):
    # Fixed position offsets are hypothetical from ARP, not a surveyed displacement.
    out={}
    for radius,az,point in offsets(station):
        d,_=geometry(la,lo,sub_lon,point,0)
        m=metrics(bt,weights,d);b=baseline["0"]["diagnostics"]
        z=out.setdefault(str(radius),{"max_abs_p10_K":{str(r):0. for r in RADII},"max_abs_cold235_fraction":{str(r):0. for r in RADII},"max_abs_nearest235_km_uncensored":None,"censoring_changes":0})
        for r in RADII:
            k=str(r);z["max_abs_p10_K"][k]=max(z["max_abs_p10_K"][k],abs(m[k]["p10_K"]-b[k]["p10_K"]))
            z["max_abs_cold235_fraction"][k]=max(z["max_abs_cold235_fraction"][k],abs(m[k]["cold_fraction_235K"]-b[k]["cold_fraction_235K"]))
        x,y=m["nearest_235"],b["nearest_235"]
        if x["right_censored"]!=y["right_censored"]:z["censoring_changes"]+=1
        if not x["right_censored"] and not y["right_censored"]:
            z["max_abs_nearest235_km_uncensored"]=max(z["max_abs_nearest235_km_uncensored"] or 0,abs(x["distance_km"]-y["distance_km"]))
    return out
def decode_hsd(data,key,platform,nominal,station,refpath,cache,sensitivity=False):
    date,clock=nominal.strftime("%Y%m%d"),nominal.strftime("%H%M")
    size=len(data)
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
                native,scan=segments.crop([path],platform,date,clock)
    if not np.array_equal(native["latitude"],np.where(geo,lat,np.nan).astype("float32"),equal_nan=True) or not np.array_equal(native["longitude"],np.where(geo,lon,np.nan).astype("float32"),equal_nan=True):raise ValueError("native vs counts geometry")
    if not np.isfinite(native["brightness_temperature_k"][geo]).all():raise ValueError("native BT missing")
    error=float(np.max(np.abs(bt-native["brightness_temperature_k"][geo])))
    if error>0.001:raise ValueError("manual cropped calibration differs from Satpy >0.001 K")
    if date in PUBLIC_DATES and clock=="0600":
        with np.load(refpath,allow_pickle=False) as f:
            if segments.compare({k:f[k] for k in f.files},native)["status"]!="agrees":raise ValueError("original full-disk reference mismatch")
    # All frames must match established regional geometry, even if archived platform differs.
    with np.load(refpath,allow_pickle=False) as f:
        for k in ("latitude","longitude"):
            if not np.array_equal(f[k],native[k],equal_nan=True):raise ValueError("reference geometry changed")
    geo_key=(platform,sub_lon,tuple(area.area_extent),str(area.crs),area.shape)
    if geo_key not in cache:
        weights=area_weights(area,geo);la,lo=lat[geo],lon[geo]
        cache[geo_key]=(weights,la,lo,{h:geometry(la,lo,sub_lon,station,h) for h in HEIGHTS})
    weights,la,lo,dist=cache[geo_key]
    if not np.array_equal(la,lat[geo]) or not np.array_equal(lo,lon[geo]):raise ValueError("cached geometry drift")
    margin=coverage_margin(station);results={}
    for height in HEIGHTS:
        d,shift=dist[height]
        if margin<DISTANCE_CAP+float(shift.max())+5:raise ValueError("search domain boundary too close")
        results[str(height)]=dict(max_shift_km=float(shift.max()),diagnostics=metrics(bt,weights,d))
    # Native sample-center membership; compare against expected disk area with
    # tolerance for raster edge and approximate parallax sensitivity mapping.
    for height,rrr in results.items():
        for radius in RADII:
            a=rrr["diagnostics"][str(radius)]["native_pixel_area_km2"]
            if not .85<=a/(np.pi*radius**2)<=1.15:raise ValueError("station disk area support outside tolerance")
    sens=coordinate_sensitivity(bt,weights,la,lo,sub_lon,station,results) if sensitivity else None
    return dict(sensitivity=sens,date=date,clock=clock,platform=platform,status="validated",segment=6,compressed_bytes=size,bzip2_streams=streams,nominal_scan=scan,hsd_timing=times,sub_lon=sub_lon,calibration_gain=cal["gain"],calibration_offset=cal["offset"],calibration_wavelength_um=cal["wave"]*1e6,calibration_valid_bits=cal["bits"],regional_pixels=int(geo.sum()),regional_invalid_count_pixels=0,regional_nonpositive_radiances=0,whole_segment_invalid_counts=full_invalid,whole_segment_nonpositive_valid_counts=full_nonpositive,manual_bt_max_error_K=error,cropped_inversion_warnings=[str(x.message)[:200] for x in local_warn],native_log_warnings=sum("invalid value encountered in log" in str(x.message) for x in native_warn),pixel_area_km2=dict(min=float(weights.min()),max=float(weights.max()),mean=float(weights.mean())),boundary_distance_km=margin,height_scenarios=results)

def native_frame_metrics(f,off):
    """Only validated public native frame contracts; no station inputs."""
    if f is None:return None,"missing_frame"
    if f.get("public_reference") is not True:raise ValueError("public frame identity required")
    if f.get("nominal_offset")!=off or not off-2<=f["scan_start_offset"]<=f["scan_end_offset"]<=off+12:return None,"timing_failed"
    if off in PRE and f["scan_end_offset"]>0:return None,"timing_failed"
    v=f["height_scenarios"]
    if set(v)!={str(h) for h in HEIGHTS}:raise ValueError("height schema")
    for h in HEIGHTS:
        z=v[str(h)]
        if set(z)!={str(r) for r in RADII}|{"nearest_235","nearest_210"}:raise ValueError("disk schema")
        for r in RADII:
            q=z[str(r)]
            if q["pixels"]<100 or not .85<=q["native_pixel_area_km2"]/(math.pi*r*r)<=1.15:return None,"coverage_failed"
            if any(not math.isfinite(q[k]) for k in SAT_DISK_FIELDS):return None,"coverage_failed"
            if any(not 150<=q[k]<=350 for k in SAT_DISK_FIELDS[:4]) or any(not 0<=q[k]<=1 for k in SAT_DISK_FIELDS[4:]):return None,"coverage_failed"
        for k in ("nearest_235","nearest_210"):
            n=z[k]
            if type(n["right_censored"]) is not bool or not 0<=n["distance_km"]<=150 or (n["right_censored"] and n["distance_km"]!=150):raise ValueError("censoring schema")
    return v,None
def record(a,b,reason=None):
    if a is None or b is None:return dict(event=None,control=None,reason=reason or "missing_field")
    if reason is not None:raise ValueError("finite feature cannot have missing reason")
    return dict(event=float(a),control=float(b),reason=None)
def native_satellite_features(e,c):
    if set(e)-set(OFFSETS) or set(c)-set(OFFSETS):raise ValueError("unexpected satellite offset")
    v={};trajectory={};fail=co.Counter()
    for off in OFFSETS:
        a,ar=native_frame_metrics(e.get(off),off);b,br=native_frame_metrics(c.get(off),off)
        reason=ar or br
        if reason:fail[reason]+=1
        v[off]=(a,b,reason)
        # Separate retrospective diagnostics from conservative issue-time eligibility.
        trajectory[off]={"predictor_eligible":off in PRE and reason is None,"reason":reason,"height_scenarios":{}}
        if reason:continue
        for h in HEIGHTS:
            x,y=a[str(h)],b[str(h)]
            trajectory[off]["height_scenarios"][str(h)]={str(r):{k:record(x[str(r)][k],y[str(r)][k]) for k in SAT_DISK_FIELDS} for r in RADII}
            # Distance-censored values are not treated as exact distances or averaged.
            trajectory[off]["height_scenarios"][str(h)]["proximity"]={k:{"event":x[k],"control":y[k]} for k in ("nearest_235","nearest_210")}
    def p(off,role,h=0):
        a,b,why=v[off];x=(a,b)[role]
        return None if why else x[str(h)]["50"]["p10_K"]
    h1=record(p(-30,0),p(-30,1),v[-30][2])
    values=[p(o,r) for r in (0,1) for o in (-90,-30)]
    h2=record(values[1]-values[0],values[3]-values[2]) if all(x is not None for x in values) else record(None,None,v[-90][2] or v[-30][2])
    return h1,h2,trajectory,dict(fail)

def native_member(t,budget,refs,cache):
    public_anchor(t);frames={};quality=[];fail=co.Counter()
    for off in OFFSETS:
        nominal=t+off*M
        try:
            base,key,size,platform=listing(nominal,budget)
            data,_,_=fetch(budget,base+"/"+p.quote(key,safe="/"),size)
            if len(data)!=size:raise ValueError("segment size mismatch")
            f=decode_hsd(data,key,platform,nominal,ARP,refs[platform],cache,off==-30)
            start=dt.datetime.fromisoformat(f["hsd_timing"]["header_start_utc"])
            end=dt.datetime.fromisoformat(f["hsd_timing"]["header_end_utc"])
            frames[off]=dict(public_reference=True,nominal_offset=off,scan_start_offset=(start-t).total_seconds()/60,scan_end_offset=(end-t).total_seconds()/60,height_scenarios={h:z["diagnostics"] for h,z in f["height_scenarios"].items()})
            quality.append(dict(offset=off,platform=platform,error_K=f["manual_bt_max_error_K"],native_log_warnings=f["native_log_warnings"],sensitivity=f["sensitivity"]))
        except Exception as ex:
            fail[type(ex).__name__]+=1
            # Public reference dates only: diagnostic details safe to log.
            print(json.dumps(dict(public_date=t.strftime("%Y%m%d"),offset=off,error_type=type(ex).__name__,error=str(ex)[:250])),flush=True)
            if "budget" in str(ex) or "transfer cap" in str(ex):break
    return frames,quality,dict(fail)
def gfs_sensitivity(a,b):
    baseline=_coastal_calculations(a,b,ARP)
    out={}
    for radius,az,point in offsets(ARP):
        m=_coastal_calculations(a,b,point)
        z=out.setdefault(str(radius),{"max_abs_q700_change_gkg":0.,"common_support_min":64,"max_domain_node_change":0})
        k="q700_coastal_gkg";z["common_support_min"]=min(z["common_support_min"],m[k]["support"])
        z["max_domain_node_change"]=max(z["max_domain_node_change"],abs(m[k]["domain_nodes"]-baseline[k]["domain_nodes"]))
        if m[k]["reason"] is not None:raise ValueError("GFS positional support")
        z["max_abs_q700_change_gkg"]=max(z["max_abs_q700_change_gkg"],*(abs(m[k][r]-baseline[k][r]) for r in ("event","control")))
    return out
def main():
    ap=argparse.ArgumentParser()
    for k in ("reference","protocol","out"):ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args()
    if hashlib.sha256(a.protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("protocol drift")
    refs={"Himawari-8":a.reference/"20251015_himawari.npz","Himawari-9":a.reference/"20260415_himawari.npz"}
    budget=Budget(CAP);cache={};models=[];members=[];quality=[];errors=[]
    for t in ANCHORS:
        try:
            g,m=native_gfs(t,budget);models.append(g)
        except Exception as ex:errors.append(dict(stage="gfs",public_date=t.strftime("%Y%m%d"),type=type(ex).__name__,message=str(ex)[:250]))
        f,q,fail=native_member(t,budget,refs,cache);members.append(f);quality.append(dict(date=t.strftime("%Y%m%d"),validated_frames=len(f),frames=q,failures=fail))
    out=dict(schema="wawp-phase5r4b2r4b-p3-native-public-v1",status="incomplete",public_only=True,anchor_utc="0700",gfs_lead_h=7,gfs_fields_decoded=9*len(models),satellite_quality=quality,errors=errors,received_bytes=budget.received,reserved_bytes=budget.reserved,budget_bytes=budget.cap,requests=budget.calls,private_pairs_accessed=0,locked_pairs_accessed=0,protocol_sha256=PROTOCOL_SHA)
    if len(models)==2:
        try:
            m=_coastal_calculations(*models,ARP)
            out["gfs_public_comparison"]={k:dict(october=x["event"],april=x["control"],support=x["support"],reason=x["reason"]) for k,x in m.items()}
            out["gfs_position_sensitivity"]=gfs_sensitivity(*models)
        except Exception as ex:errors.append(dict(stage="gfs_features",type=type(ex).__name__,message=str(ex)[:250]))
    try:
        h1,h2,traj,fail=native_satellite_features(*members)
        out["satellite_paired_reference"]={"h1_oct_apr":h1,"h2_oct_apr":h2,"valid_offsets":sum(v["reason"] is None for v in traj.values()),"potential_predictor_offsets":sum(v["predictor_eligible"] for v in traj.values()),"missing_reasons":fail,"unshifted_p10_50km_by_offset":{str(o):v["height_scenarios"].get("0",{}).get("50",{}).get("p10_K") for o,v in traj.items()}}
    except Exception as ex:errors.append(dict(stage="satellite_features",type=type(ex).__name__,message=str(ex)[:250]))
    if not errors and len(models)==2 and all(v["validated_frames"]==19 for v in quality) and out.get("satellite_paired_reference",{}).get("valid_offsets")==19 and all(x["reason"] is None for x in out["gfs_public_comparison"].values()):out["status"]="native_public_integration_pass_real_disabled"
    out["notes"]=["Fixed public reference dates only, no event/control labels; October/April comparison not rainfall evidence. Virtual anchor 0700 aligns GFS f007 and satellite trajectory.","Generalized clock-aware GRIB and HSD decoders reuse validated parameter/unit/calibration/geometry kernels. Full native HSD calibration cross-check per frame, cached geometry, exact public 0600 reference cross-check. Coordinate perturbations only unshifted metrics at -30 per date; not AWOS surveyed position.","Budget reserves maximum response bytes before each attempt, including one overflow byte; no automatic retry. No real cohort access, storage, or production changes."]
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n");print(json.dumps(out,allow_nan=False),flush=True)
    if out["status"]!="native_public_integration_pass_real_disabled":raise SystemExit(1)
if __name__=="__main__":main()
