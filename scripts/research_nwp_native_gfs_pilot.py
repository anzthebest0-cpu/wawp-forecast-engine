"""Public GFS 0.25 degree native APCP pilot. No station observations."""
import hashlib,json,re,sys,urllib.request,urllib.error
from pathlib import Path
from datetime import datetime
from eccodes import codes_grib_new_from_file,codes_get,codes_get_string,codes_grib_find_nearest,codes_release
LAT,LON=-4.3449888889,121.522175
def request(url,cap,byte_range=None):
    h={"User-Agent":"WAWP bounded public archive feasibility/1.0"}
    if byte_range:h["Range"]=f"bytes={byte_range[0]}-{byte_range[1]}"
    with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=45) as r:
        if byte_range:
            a,b=byte_range
            if r.status!=206 or not re.fullmatch(fr"bytes {a}-{b}/\d+",r.headers.get("Content-Range","")):raise ValueError("range not honored")
        elif r.status!=200:raise ValueError("index HTTP")
        data=r.read(cap+1)
        if len(data)>cap or (byte_range and len(data)!=byte_range[1]-byte_range[0]+1):raise ValueError("byte cap or mismatch")
        return data
def locate(index,lead):
    lines=index.decode("utf-8").splitlines();matches=[]
    for j,l in enumerate(lines[:-1]):
        p=l.split(":");n=lines[j+1].split(":")
        if len(p)>=6 and p[3]=="APCP" and p[4]=="surface" and p[5]==f"{lead-6}-{lead} hour acc fcst":
            a,b=int(p[1]),int(n[1])-1
            if 0<b-a+1<=1_000_000:matches.append((a,b))
    if len(matches)!=1:raise ValueError("APCP identity ambiguous or missing")
    return matches[0]
def decode(p,date,lead):
    with p.open("rb") as stream:
        g=codes_grib_new_from_file(stream)
        if g is None:raise ValueError("not GRIB")
        try:
            unit=codes_get_string(g,"units");steps=codes_get_string(g,"stepUnits")
            if int(codes_get(g,"dataDate"))!=int(date) or int(codes_get(g,"dataTime"))!=0:raise ValueError("init")
            if codes_get_string(g,"stepType")!="accum" or int(codes_get(g,"startStep"))!=lead-6 or int(codes_get(g,"endStep"))!=lead or steps not in ("h","1"):raise ValueError("interval")
            if unit not in ("kg m**-2","kg m-2","kg m^-2","mm") or codes_get_string(g,"typeOfLevel")!="surface":raise ValueError("units or level")
            if codes_get_string(g,"shortName") not in ("tp","apcp"):raise ValueError("parameter")
            n=codes_grib_find_nearest(g,LAT,LON)[0]
            lat,lon,value,dist=map(float,(n["lat"],n["lon"],n["value"],n["distance"]))
            if not 0<=value<=500 or dist>30:raise ValueError("grid")
            return dict(data_date=date,data_time=0,start_step_h=lead-6,end_step_h=lead,units=unit,grid_type=codes_get_string(g,"gridType"),grid_lat=lat,grid_lon=lon,distance_km=dist,precipitation_mm=value)
        finally:codes_release(g)
def main():
    out=Path(sys.argv[1]);tmp=Path(sys.argv[2]);tmp.mkdir(mode=0o700,parents=True,exist_ok=True);results=[]
    for date in ("20251215","20260115","20260615"):
        for lead in (12,18):
            url=f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{date}/00/atmos/gfs.t00z.pgrb2.0p25.f{lead:03d}"
            stage="index";p=tmp/"sample.grb2"
            try:
                idx=request(url+".idx",200_000);stage="range_plan";a,b=locate(idx,lead)
                stage="range_transfer";data=request(url,b-a+1,(a,b))
                if not data.startswith(b"GRIB") or not data.endswith(b"7777"):raise ValueError("GRIB envelope")
                p.write_bytes(data);stage="decode";q=decode(p,date,lead)
                results.append(dict(status="accepted",date=date,lead=lead,index_bytes=len(idx),message_bytes=len(data),message_sha256=hashlib.sha256(data).hexdigest(),**q))
            except Exception as e:results.append(dict(status="rejected",date=date,lead=lead,stage=stage,http=e.code if isinstance(e,urllib.error.HTTPError) else None))
            finally:p.unlink(missing_ok=True)
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(schema="wawp-native-gfs-decode-pilot-v1",planned=6,accepted=sum(x["status"]=="accepted" for x in results),results=results,notes=["Public source only, no observations, six fixed samples, no bulk acquisition","Native six-hour APCP message nearest grid point; no provider comparison or skill claim"]),indent=2)+"\n")
if __name__=="__main__":main()
