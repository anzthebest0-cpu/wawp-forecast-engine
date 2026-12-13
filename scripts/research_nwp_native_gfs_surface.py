"""One archived NOAA GFS cycle, three fixed leads, four instantaneous surface fields."""
import hashlib,json,math,sys,urllib.error
from pathlib import Path
from datetime import datetime,timedelta,timezone
from eccodes import codes_new_from_message,codes_get,codes_get_string,codes_grib_find_nearest,codes_release
from scripts.research_nwp_native_gfs_pilot import request
from src.scrape_openmeteo import LATITUDE,LONGITUDE
DATE="20261212"
CYCLE="12"
LEADS=(12,48,96)
FIELDS={"temperature":("TMP","2 m above ground",0,0,0,2,"K"),
        "dewpoint":("DPT","2 m above ground",0,0,6,2,"K"),
        "u_wind":("UGRD","10 m above ground",0,2,2,10,"m s**-1"),
        "v_wind":("VGRD","10 m above ground",0,2,3,10,"m s**-1")}
CAP=20_000_000
def ranges(idx,lead):
    lines=idx.decode("utf-8").splitlines();out={}
    for j,l in enumerate(lines[:-1]):
        p=l.split(":")
        if len(p)<6 or p[5]!=f"{lead} hour fcst":continue
        for key,(var,lev,*_) in FIELDS.items():
            if p[3:5]!=[var,lev]:continue
            a,b=int(p[1]),int(lines[j+1].split(":")[1])-1
            if key in out or not 0<b-a+1<=1_500_000:raise ValueError("field identity or cap")
            out[key]=(a,b)
    if set(out)!=set(FIELDS):raise ValueError("incomplete index")
    return out
def decode(data,key,lead):
    if data[:4]!=b"GRIB" or data[-4:]!=b"7777" or int.from_bytes(data[8:16],"big")!=len(data):raise ValueError("message envelope")
    _,_,d,c,n,z,unit=FIELDS[key];g=codes_new_from_message(data)
    try:
        if tuple(int(codes_get(g,k)) for k in ("discipline","parameterCategory","parameterNumber"))!=(d,c,n):raise ValueError("parameter")
        init=datetime.strptime(DATE+CYCLE,"%Y%m%d%H").replace(tzinfo=timezone.utc);valid=init+timedelta(hours=lead)
        if tuple(int(codes_get(g,k)) for k in ("dataDate","dataTime","validityDate","validityTime"))!=(int(DATE),1200,int(valid.strftime("%Y%m%d")),valid.hour*100):raise ValueError("clock")
        if codes_get_string(g,"typeOfLevel")!="heightAboveGround" or int(codes_get(g,"level"))!=z or codes_get_string(g,"stepType")!="instant" or int(codes_get(g,"endStep"))!=lead:raise ValueError("level or step")
        units=codes_get_string(g,"units")
        if units not in ((unit,) if unit=="K" else ("m s**-1","m s-1","m/s")):raise ValueError("units")
        if codes_get_string(g,"gridType")!="regular_ll" or any(abs(float(codes_get(g,k))-.25)>1e-6 for k in ("iDirectionIncrementInDegrees","jDirectionIncrementInDegrees")):raise ValueError("grid")
        p=codes_grib_find_nearest(g,LATITUDE,LONGITUDE)[0];value=float(p["value"])
        if not math.isfinite(value) or float(p["distance"])>30 or (unit=="K" and not 223.15<=value<=333.15) or (unit!="K" and abs(value)>100):raise ValueError("point")
        return value,dict(units=units,grid_lat=float(p["lat"]),grid_lon=float(p["lon"]),distance_km=float(p["distance"]),message_bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
    finally:codes_release(g)
def run(out):
    rows=[];reserved=received=0;requests=0
    def fetch(url,cap,rg=None):
        nonlocal reserved,received,requests
        if reserved+cap+1>CAP:raise ValueError("total transfer cap")
        reserved+=cap+1;requests+=1;data=request(url,cap,rg);received+=len(data);return data
    for lead in LEADS:
        url=f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{DATE}/{CYCLE}/atmos/gfs.t{CYCLE}z.pgrb2.0p25.f{lead:03d}"
        stage="index"
        try:
            idx=fetch(url+".idx",200_000);stage="plan";plan=ranges(idx,lead)
            values={};meta={}
            for k,(a,b) in plan.items():
                stage="range_"+k;data=fetch(url,b-a+1,(a,b));stage="decode_"+k
                values[k],meta[k]=decode(data,k,lead)
            if len({(x["grid_lat"],x["grid_lon"]) for x in meta.values()})!=1:raise ValueError("grid mismatch")
            t=values["temperature"]-273.15;td=values["dewpoint"]-273.15
            u,v=values["u_wind"],values["v_wind"];speed=math.hypot(u,v)*1.9438444924406
            rows.append(dict(lead_h=lead,status="accepted",fields=meta,temperature_c=t,dewpoint_c=td,dewpoint_le_temperature=td<=t,wind_speed_kt=speed,wind_direction_deg=(math.degrees(math.atan2(-u,-v))%360 if speed>0 else None)))
        except Exception as e:
            rows.append(dict(lead_h=lead,status="rejected",stage=stage,error_class=type(e).__name__,http=e.code if isinstance(e,urllib.error.HTTPError) else None))
            if isinstance(e,urllib.error.HTTPError) and e.code==429:break
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(status="public_native_technical_probe_only",cycle=f"{DATE}T{CYCLE}Z",point=[LATITUDE,LONGITUDE],planned_leads=list(LEADS),accepted_leads=sum(x["status"]=="accepted" for x in rows),accepted_fields=sum(len(x.get("fields",{})) for x in rows),requests=requests,bytes_received=received,bytes_reserved=reserved,byte_cap=CAP,results=rows,limits=["Native nearest 0.25-degree grid is not Open-Meteo interpolated/downscaled GFS","No retrospective issue availability, continuous hourly completeness, or verification skill established","No operational substitution or model weighting change","Configured point is not a surveyed station coordinate"]),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]))
