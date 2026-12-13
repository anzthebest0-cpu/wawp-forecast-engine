"""Bounded DWD native ICON temperature point probe; no production integration."""
import bz2, datetime as dt, hashlib, json, math, pathlib, sys, urllib.request, urllib.error
import numpy as np
import eccodes as ec
from src.scrape_openmeteo import LATITUDE,LONGITUDE

INIT=dt.datetime(2026,12,13,0,tzinfo=dt.timezone.utc)
ROOT="https://opendata.dwd.de/weather/nwp/"
LEADS=(12,48,96)
CAP=16*1024**2
TOTAL=80*1024**2
DECODE_CAP=40*1024**2

class Probe:
    def __init__(self):
        self.received=0;self.calls=[];self.stop=False
    def fetch(self,url):
        if self.stop or len(self.calls)>=10 or self.received+CAP+1>TOTAL:raise ValueError("transfer_or_request_cap")
        entry={"status":"started"};self.calls.append(entry)
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"TITAN-bounded-research/1.0"}),timeout=35) as r:
                size=r.headers.get("Content-Length")
                if size is not None and int(size)>CAP:raise ValueError("content_length_cap")
                b=r.read(CAP+1)
            self.received+=len(b)
            if len(b)>CAP:raise ValueError("response_cap")
            entry.update(status="ok",bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
            if b.startswith(b"BZh"):
                z=bz2.BZ2Decompressor();b=z.decompress(b,max_length=DECODE_CAP+1)
                if len(b)>DECODE_CAP or not z.eof or z.unused_data:raise ValueError("bzip2_envelope")
            if b[:4]!=b"GRIB" or b[-4:]!=b"7777" or len(b)<16 or int.from_bytes(b[8:16],"big")!=len(b):raise ValueError("grib_envelope")
            return b
        except urllib.error.HTTPError as e:
            entry.update(status="http_error",http=e.code)
            if e.code in (401,403,429):self.stop=True
            raise
        except Exception as e:
            entry.update(status="failed",error_class=type(e).__name__)
            raise
    def read(self,p,lead):
        clock=INIT.strftime("%Y-%m-%dT%H")+"%3A00";cycle=INIT.strftime("%Y%m%d%H")
        modern=f"{ROOT}v1/m/icon/p/{p}/r/{clock}/s/PT{lead:03d}H00M.grib2"
        suffix=f"time-invariant_{cycle}_{p}" if p in ("CLAT","CLON") else f"single-level_{cycle}_{lead:03d}_{p}"
        legacy=f"{ROOT}icon/grib/00/{p.lower()}/icon_global_icosahedral_{suffix}.grib2.bz2"
        try:b=self.fetch(modern);route="v1"
        except urllib.error.HTTPError as e:
            if e.code!=404 or self.stop:raise
            b=self.fetch(legacy);route="legacy"
        g=ec.codes_new_from_message(b)
        try:
            get=lambda k:ec.codes_get(g,k)
            if get("gridType")!="unstructured_grid":raise ValueError("native_grid")
            n=int(get("numberOfDataPoints"));uuid=str(get("uuidOfHGrid"))
            if not 1000000<=n<=10000000 or not uuid:raise ValueError("grid_identity")
            v=np.asarray(ec.codes_get_array(g,"values"),float)
            if len(v)!=n:raise ValueError("grid_length")
            if get("bitmapPresent"):v[np.asarray(ec.codes_get_array(g,"bitmap"))==0]=np.nan
            m={k:get(k) for k in ("shortName","paramId","units","typeOfLevel","stepType","dataDate","dataTime","validityDate","validityTime")}
            m.update(uuid=uuid,count=n,route=route,grib_sha256=hashlib.sha256(b).hexdigest())
            if p=="T_2M":
                valid=INIT+dt.timedelta(hours=lead)
                if (m["dataDate"],m["dataTime"],m["validityDate"],m["validityTime"])!=(int(cycle[:8]),0,int(valid.strftime("%Y%m%d")),valid.hour*100):raise ValueError("time_identity")
                if (int(get("discipline")),int(get("parameterCategory")),int(get("parameterNumber")))!=(0,0,0) or m["units"]!="K" or m["typeOfLevel"]!="heightAboveGround" or int(get("level"))!=2 or m["stepType"]!="instant" or int(get("endStep"))!=lead:raise ValueError("temperature_identity")
            return v,m
        finally:ec.codes_release(g)

def coord(v,m,axis):
    u=str(m["units"]).lower()
    if u in ("rad","radian","radians"):v=np.degrees(v)
    elif u not in ("degree","degrees","degrees_east","degrees_north","deg","deg e","deg n","degree e","degree n"):raise ValueError("coordinate_units")
    if (m["shortName"],m["paramId"])!=("tlat",250003) if axis=="lat" else (m["shortName"],m["paramId"])!=("tlon",250004):raise ValueError("coordinate_identity")
    if not np.isfinite(v).all():raise ValueError("coordinate_missing")
    if axis=="lat" and (v.min()<-90 or v.max()>90 or v.min()>-80 or v.max()<80):raise ValueError("latitude_range")
    if axis=="lon" and (v.min()<-360 or v.max()>360):raise ValueError("longitude_range")
    return v

def run(out):
    p=Probe();rows=[];stage="coordinates";result={"cycle_utc":INIT.isoformat(),"point":[LATITUDE,LONGITUDE],"planned_leads":list(LEADS),"results":rows}
    try:
        la,lm=p.read("CLAT",0);lo,om=p.read("CLON",0)
        if (lm["uuid"],lm["count"])!=(om["uuid"],om["count"]):raise ValueError("coordinate_grid_mismatch")
        la,lo=coord(la,lm,"lat"),coord(lo,om,"lon")
        phi=np.radians(la);lam=np.radians(lo-LONGITUDE);a=math.radians(LATITUDE)
        cos=np.sin(phi)*math.sin(a)+np.cos(phi)*math.cos(a)*np.cos(lam)
        ix=int(np.argmax(cos));dist=6371.0088*math.acos(float(np.clip(cos[ix],-1,1)))
        if dist>25:raise ValueError("point_distance")
        result["grid"]={"uuid":lm["uuid"],"cells":lm["count"],"latitude":float(la[ix]),"longitude":float((lo[ix]+180)%360-180),"distance_km":dist,"coordinate_hashes":[lm["grib_sha256"],om["grib_sha256"]]}
        for lead in LEADS:
            stage="temperature_"+str(lead)
            try:
                v,m=p.read("T_2M",lead)
                if (m["uuid"],m["count"])!=(lm["uuid"],lm["count"]):raise ValueError("field_grid_mismatch")
                t=float(v[ix]-273.15)
                if not math.isfinite(t) or not -10<=t<=55:raise ValueError("point_temperature_range")
                rows.append({"lead_h":lead,"status":"accepted","temperature_c":t,"metadata":m})
            except Exception as e:
                rows.append({"lead_h":lead,"status":"rejected","error_class":type(e).__name__,"http":e.code if isinstance(e,urllib.error.HTTPError) else None,"validation":str(e) if isinstance(e,ValueError) and str(e).replace("_","").isalnum() and len(str(e))<60 else None})
                if p.stop:break
    except Exception as e:
        result["failure"]={"stage":stage,"error_class":type(e).__name__,"http":e.code if isinstance(e,urllib.error.HTTPError) else None,"validation":str(e) if isinstance(e,ValueError) and str(e).replace("_","").isalnum() and len(str(e))<60 else None}
    result.update(accepted_leads=sum(r["status"]=="accepted" for r in rows),requests=p.calls,bytes_received=p.received,byte_cap=TOTAL,limits=["DWD ICON global native nearest centre, not Open-Meteo ICON seamless downscaling","Three temperature leads only; no continuous horizon, provider overlap, receipt chronology or forecast skill established","No model substitution, production changes or permanent GRIB archive","Configured station point not independently surveyed"])
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("ICON native accepted leads:",result["accepted_leads"],"of",len(LEADS),flush=True)
if __name__=="__main__":run(pathlib.Path(sys.argv[1]))
