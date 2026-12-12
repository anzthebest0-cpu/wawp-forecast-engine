"""R4b-P0: fixed public references only; no private manifest, AWOS or pilot provider."""
from __future__ import annotations
import argparse,datetime as dt,hashlib,json,math
from pathlib import Path
import numpy as np
import eccodes as ec
from scripts.probe_public_multiscale_archives import GFS,request,parse_index
from scripts.research_spherical_ops import canonical
from scripts.research_integrated_features import ARP,PROTOCOL_SHA,_coastal_calculations,coastal_features
import scripts.research_satellite_method as sat
DATES=("20251015","20260415")
GFS_CAP=32_000_000
SAT_CAP=5_000_000
USED=0
FIELDS={
 "ps":("PRES","surface",(0,3,0),"Pa"),
 "q700":("SPFH","700 mb",(0,1,0),"kg/kg"),
 "t700":("TMP","700 mb",(0,0,0),"K"),
 "omega700":("VVEL","700 mb",(0,2,8),"Pa/s"),
 "omega500":("VVEL","500 mb",(0,2,8),"Pa/s"),
 "u850":("UGRD","850 mb",(0,2,2),"m/s"),
 "v850":("VGRD","850 mb",(0,2,3),"m/s"),
 "u500":("UGRD","500 mb",(0,2,2),"m/s"),
 "v500":("VGRD","500 mb",(0,2,3),"m/s")}
UNIT_ALIASES={"Pa":{"Pa"},"K":{"K"},"kg/kg":{"kg kg**-1","kg kg-1","kg/kg","1"},"m/s":{"m s**-1","m s-1","m/s"},"Pa/s":{"Pa s**-1","Pa s-1","Pa/s"}}
def fixed(date):
    if date not in DATES:raise ValueError("public reference date not authorized")
def get(url,limit,byte_range=None):
    global USED
    if limit<=0 or limit>GFS_CAP-USED:raise ValueError("GFS response budget")
    data,h,status=request(url,limit,byte_range);USED+=len(data)
    return data,h,status
def ranges(rows):
    plan={}
    for key,(var,lev,_,_) in FIELDS.items():
        ix=[i for i,r in enumerate(rows) if r[1:3]==(var,lev)]
        if len(ix)!=1 or ix[0]+1>=len(rows):raise ValueError("missing or ambiguous inventory: "+key)
        i=ix[0];a,z=rows[i][0],rows[i+1][0]-1
        if not 16<z-a+1<=4_000_000:raise ValueError("invalid GRIB range size")
        plan[key]=(a,z)
    return plan
def normalize_unit(key,unit):
    standard=FIELDS[key][3]
    if unit not in UNIT_ALIASES[standard]:raise ValueError("unexpected GRIB unit "+key+": "+str(unit))
    return standard
def decode(data,key,date):
    var,lev,params,standard=FIELDS[key]
    gid=ec.codes_new_from_message(data)
    try:
        if tuple(int(ec.codes_get(gid,k)) for k in ("discipline","parameterCategory","parameterNumber"))!=params:raise ValueError("GRIB parameter identity "+key)
        if tuple(int(ec.codes_get(gid,k)) for k in ("dataDate","dataTime","validityDate","validityTime"))!=(int(date),0,int(date),600):raise ValueError("GRIB clock "+key)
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
def gfs(date):
    fixed(date)
    stem=f"{GFS}/gfs.{date}/00/atmos/gfs.t00z.pgrb2.0p25.f006"
    rows=parse_index(get(stem+".idx",2_000_000)[0]);plan=ranges(rows)
    if sum(z-a+1 for a,z in plan.values())>GFS_CAP-USED:raise ValueError("planned GFS range budget")
    fields={};meta={}
    for key,(a,z) in plan.items():
        size=z-a+1;data,h,status=get(stem,size,f"bytes={a}-{z}")
        cr={k.lower():v for k,v in h.items()}.get("content-range","")
        if status!=206 or not cr.startswith(f"bytes {a}-{z}/") or len(data)!=size or data[:4]!=b"GRIB" or data[-4:]!=b"7777" or int.from_bytes(data[8:16],"big")!=size:raise ValueError("invalid GRIB response")
        yy,xx,v,details=decode(data,key,date);fields[key]=v;meta[key]=dict(details,source_bytes=size)
    return dict(public_reference=date,synthetic=False,lat=yy,lon=xx,lead_h=6,fields=fields,units={k:x[3] for k,x in FIELDS.items()}),meta
def public_gfs_pair(a,b):
    if (a.get("public_reference"),b.get("public_reference"))!=DATES or a.get("synthetic") is not False or b.get("synthetic") is not False:raise ValueError("public adapter identity")
    v=_coastal_calculations(a,b,ARP)
    # Rename kernel event/control labels; these dates have NO rainfall roles.
    return {k:dict(reference_oct=x["event"],reference_apr=x["control"],common_nodes=x["support"],domain_nodes=x["domain_nodes"],reason=x["reason"]) for k,x in v.items()}
def validate_sat_row(x,date,clock):
    fixed(date)
    if clock not in ("0600","0630","0700"):raise ValueError("public frame clock")
    plat="Himawari-8" if date==DATES[0] else "Himawari-9"
    if (x.get("date"),x.get("clock"),x.get("platform"),x.get("status"),x.get("segment"),x.get("regional_pixels"),x.get("regional_invalid_count_pixels"),x.get("regional_nonpositive_radiances"))!=(date,clock,plat,"validated",6,82490,0,0):raise ValueError("satellite identity or quality")
    if x.get("cropped_inversion_warnings")!=[] or not 0<=x.get("manual_bt_max_error_K",math.inf)<=.001:raise ValueError("satellite calibration gate")
    nominal=dt.datetime.strptime(date+clock,"%Y%m%d%H%M")
    a=dt.datetime.fromisoformat(x["hsd_timing"]["header_start_utc"]);z=dt.datetime.fromisoformat(x["hsd_timing"]["header_end_utc"])
    if not nominal-dt.timedelta(minutes=2)<=a<=z<=nominal+dt.timedelta(minutes=12):raise ValueError("satellite timing")
    out={}
    if set(x["height_scenarios"])!={str(h) for h in sat.HEIGHTS}:raise ValueError("satellite height gate")
    for h in sat.HEIGHTS:
        v=x["height_scenarios"][str(h)]["diagnostics"]
        for radius in sat.RADII:
            m=v[str(radius)]
            if not 150<=m["p10_K"]<=350 or m["pixels"]<100 or not .85<=m["native_pixel_area_km2"]/(np.pi*radius**2)<=1.15:raise ValueError("satellite spatial support")
        out[str(h)]=v["50"]["p10_K"]
    return out
def read_prior(report):
    if (report.get("schema"),report.get("status"),report.get("validated_frames"),report.get("validation_scope"))!=("wawp-phase5r4b2r2-satellite-method-v1","technical_pass",6,"six_public_frames"):raise ValueError("R2b artifact contract")
    if tuple(report.get("bbox",()))!=sat.BBOX or report.get("station_basis")!="official airport reference, AWOS surveyed position unverified":raise ValueError("R2b geometry")
    rows={(x["date"],x["clock"]):x for x in report["results"]}
    expected={(d,c) for d in DATES for c in ("0600","0630","0700")}
    if len(report["results"])!=6 or set(rows)!=expected:raise ValueError("R2b frame membership")
    for (d,c),x in rows.items():validate_sat_row(x,d,c)
    return rows
def public_temporal(rows):
    result={}
    # Artificial timing anchor 07:30, not an observed event or an hourly label.
    for d in DATES:
        anchor=dt.datetime.strptime(d+"0730","%Y%m%d%H%M")
        v={}
        for c,off in (("0600",-90),("0700",-30)):
            nominal=dt.datetime.strptime(d+c,"%Y%m%d%H%M")
            if (nominal-anchor).total_seconds()!=off*60 or nominal+dt.timedelta(minutes=30)>anchor:raise ValueError("conservative availability")
            if dt.datetime.fromisoformat(rows[(d,c)]["hsd_timing"]["header_end_utc"])>anchor:raise ValueError("post-anchor scan")
            v[c]=validate_sat_row(rows[(d,c)],d,c)
        result[d]={"virtual_anchor_utc":"0730","p10_Aminus30_K":v["0700"],"delta_Aminus90_to_Aminus30_K":{h:v["0700"][h]-v["0600"][h] for h in v["0600"]}}
    return result
def main():
    p=argparse.ArgumentParser()
    for k in ("reference","prior","protocol","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    if hashlib.sha256(a.protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("protocol drift")
    report=dict(schema="wawp-phase5r4b2r4b-public-adapter-v1",status="incomplete",public_only=True,private_observations_accessed=False,pilot_pairs_accessed=0,locked_pairs_accessed=0,protocol_sha256=PROTOCOL_SHA,gfs={},satellite={},errors=[])
    models=[]
    for d in DATES:
        before=USED
        try:
            x,m=gfs(d);models.append(x);report["gfs"][d]=dict(status="decoded",fields=m,transfer_bytes=USED-before)
        except Exception as ex:report["errors"].append(dict(stage="gfs",date=d,error_type=type(ex).__name__,error=str(ex)[:350]))
    if len(models)==2:
        try:
            g=public_gfs_pair(*models);report["coastal_public_comparison"]=g
            if any(x["reason"] is not None for x in g.values()):raise ValueError("coastal common support gate")
        except Exception as ex:report["errors"].append(dict(stage="coastal",error_type=type(ex).__name__,error=str(ex)[:350]))
    try:
        rows=read_prior(json.loads(a.prior.read_text()))
        sat.CAP=SAT_CAP
        d,c=DATES[1],"0700";fresh=sat.frame(d,c,ARP,a.reference/f"{d}_himawari.npz")
        prior=validate_sat_row(rows[(d,c)],d,c);new=validate_sat_row(fresh,d,c)
        err=max(abs(new[h]-prior[h]) for h in new)
        if err>1e-6:raise ValueError("fresh satellite p10 differs from reference")
        rows[(d,c)]=fresh
        report["satellite"]=dict(status="validated",reused_public_frames=5,new_public_frames=1,new_frame_date=d,new_frame_clock=c,new_frame_p10_max_difference_K=err,new_frame_calibration_error_K=fresh["manual_bt_max_error_K"],new_frame_native_log_warnings=fresh["native_log_warnings"],public_temporal=public_temporal(rows))
    except Exception as ex:report["errors"].append(dict(stage="satellite",error_type=type(ex).__name__,error=str(ex)[:350]))
    report.update(gfs_transfer_bytes=USED,satellite_transfer_bytes=sat.used,total_successful_public_transfer_bytes=USED+sat.used,budget_bytes=GFS_CAP+SAT_CAP)
    if not report["errors"] and len(models)==2 and report["satellite"].get("status")=="validated":report["status"]="public_adapter_pass_not_real_pilot"
    report["notes"]=["Two fixed public reference dates, no event/control or rainfall labels; GFS valid 0600, satellite virtual anchor 0730 only for timing contract. Not a synchronized event analysis.","Public GFS kernel uses same pure coastal calculations as R4a; synthetic wrapper remains gated. Native HSD adapter re-decodes one H9 frame, reuses five aggregate rows. No real cohort adapter or persistence enabled.","No AWOS, private source access, production or R2 changes. Response budget counts successful returned payload bytes only."]
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n");print(json.dumps(report,allow_nan=False),flush=True)
    if report["status"]!="public_adapter_pass_not_real_pilot":raise SystemExit(1)
if __name__=="__main__":main()
