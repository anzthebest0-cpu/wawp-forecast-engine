"""Latest-only WAWP model sounding cache; no wind or permanent storage.

Native GRIB fields, nearest model grid point, independently validated model init
and valid times. Raw messages are processed in memory, never archived.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import hashlib
import io
import json
import math
import shutil
import time
import urllib.parse
import urllib.request
import eccodes as ec
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from metpy.plots import SkewT
from metpy.units import units

UTC = timezone.utc
LAT, LON = -4.338158, 121.524047
LEVELS = (1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100)
CORE = (925, 850, 700, 600, 500, 400, 300, 250, 200)
WANT = {(v,p) for v in ("t","q") for p in LEVELS} | {("sp",0),("2t",0),("2d",0)}
MODELS = {"gfs":"GFS 0.25°","ifs-025":"IFS 0.25°","ifs-010":"IFS 0.10°"}
CAP = 160 * 1024**2
MAX_FIELD = 8 * 1024**2

class Budget:
    def __init__(self, seconds=210, cap=CAP):
        self.deadline=time.monotonic()+seconds
        self.cap=cap
        self.used=0
    def fetch(self,url,cap,interval=None):
        remaining=self.deadline-time.monotonic()
        cap=min(cap,self.cap-self.used)
        if remaining<=0 or cap<=0 or (interval and interval[1]>cap):
            raise ValueError("Transfer/time budget exhausted")
        parsed=urllib.parse.urlsplit(url)
        if parsed.scheme!="https" or parsed.hostname not in ("data.ecmwf.int","nomads.ncep.noaa.gov"):
            raise ValueError("Unexpected source")
        headers={"User-Agent":"TITAN-WAWP-profile/1.0","Accept-Encoding":"identity"}
        if interval:
            start,size=interval
            headers["Range"]=f"bytes={start}-{start+size-1}"
        with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=min(18,remaining)) as response:
            if urllib.parse.urlsplit(response.geturl()).hostname!=parsed.hostname:
                raise ValueError("Unexpected redirect")
            if interval and (response.status!=206 or not response.headers.get("Content-Range","").startswith(f"bytes {start}-{start+size-1}/")):
                raise ValueError("Range not honored")
            data=response.read(cap+1)
        self.used+=len(data)
        if not data or len(data)>cap or (interval and len(data)!=interval[1]):
            raise ValueError("Invalid payload size")
        return data

def key_for(g):
    get=lambda k:ec.codes_get(g,k)
    typ=get("typeOfLevel")
    code=tuple(get(k) for k in ("discipline","parameterCategory","parameterNumber"))
    if typ=="isobaricInhPa":
        name={(0,0,0):"t",(0,1,0):"q"}.get(code)
        return (name,int(get("level")))
    if typ=="surface" and code==(0,3,0):
        return ("sp",0)
    if typ=="heightAboveGround" and get("level")==2:
        return ({(0,0,0):"2t",(0,0,6):"2d"}.get(code),0)
    return (None,0)

def read_point(g,key,cycle,valid,dx):
    get=lambda k:ec.codes_get(g,k)
    if key_for(g)!=key or get("stepType")!="instant":
        raise ValueError("Wrong GRIB field")
    for stamp,dk,tk in ((cycle,"dataDate","dataTime"),(valid,"validityDate","validityTime")):
        if (get(dk),get(tk))!=(int(stamp.strftime("%Y%m%d")),int(stamp.strftime("%H%M"))):
            raise ValueError("Wrong GRIB time")
    if get("gridType")!="regular_ll" or any(abs(get(k)-dx)>1e-6 for k in ("iDirectionIncrementInDegrees","jDirectionIncrementInDegrees")):
        raise ValueError("Wrong grid")
    var,p=key
    allowed={"t":("K",),"2t":("K",),"2d":("K",),"q":("kg kg**-1","kg kg-1","kg/kg"),"sp":("Pa",)}
    if get("units") not in allowed[var]:
        raise ValueError("Wrong units")
    nearest=ec.codes_grib_find_nearest(g,LAT,LON)[0]
    lat,lon,value=float(nearest["lat"]),float(nearest["lon"])%360,float(nearest["value"])
    if abs(lat-LAT)>dx*.51 or abs(lon-LON)>dx*.51:
        raise ValueError("Unexpected nearest point")
    if get("bitmapPresent"):
        # ecCodes reports the missing sentinel for a masked nearest point.
        if value==float(get("missingValue")):
            raise ValueError("Missing nearest point")
    lo,hi={"t":(170,340),"2t":(180,340),"2d":(150,340),"q":(0,.06),"sp":(30000,110000)}[var]
    if not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError("Point outside physical QC")
    return value,(round(lat,5),round(lon,5))

def insert(fields,points,key,g,cycle,valid,dx):
    if key in fields:
        raise ValueError("Duplicate field")
    value,point=read_point(g,key,cycle,valid,dx)
    fields[key]=value
    points.add(point)

def ecmwf_index(budget,cycle,valid,model):
    dx="0p1" if model=="ifs-010" else "0p25"
    lead=int((valid-cycle).total_seconds()/3600)
    root=f"https://data.ecmwf.int/forecasts/{cycle:%Y%m%d}/{cycle:%H}z/ifs/{dx}/oper/{cycle:%Y%m%d%H}0000-{lead}h-oper-fc"
    entries={}
    for suffix in ("-pl","-sfc") if dx=="0p1" else ("",):
        raw=budget.fetch(root+suffix+".index",4*1024**2)
        for line in raw.splitlines():
            if not line.strip(): continue
            row=json.loads(line)
            level=row.get("levtype")
            if level not in ("pl","sfc"): continue
            key=(row.get("param"),int(row["levelist"]) if level=="pl" else 0)
            if key not in WANT: continue
            start,size=row["_offset"],row["_length"]
            if key in entries or type(start) is not int or type(size) is not int or start<0 or not 0<size<=MAX_FIELD:
                raise ValueError("Invalid/duplicate index range")
            entries[key]=(root+suffix+".grib2",start,size)
    required={(v,p) for v in ("t","q") for p in CORE}|{("sp",0),("2t",0),("2d",0)}
    if required-set(entries):
        raise ValueError("Incomplete index")
    return entries

def read_ifs(budget,cycle,valid,model,entries):
    dx=.1 if model=="ifs-010" else .25
    fields,points={},set()
    if sum(x[2] for x in entries.values())>budget.cap-budget.used:
        raise ValueError("Insufficient byte budget for complete profile")
    for key,(url,start,size) in sorted(entries.items()):
        raw=budget.fetch(url,size,(start,size))
        if not raw.startswith(b"GRIB") or not raw.endswith(b"7777"):
            raise ValueError("Malformed GRIB")
        g=ec.codes_new_from_message(raw)
        try: insert(fields,points,key,g,cycle,valid,dx)
        finally: ec.codes_release(g)
    return fields,points

def gfs_url(cycle,valid):
    lead=int((valid-cycle).total_seconds()/3600)
    q={"dir":cycle.strftime("/gfs.%Y%m%d/%H/atmos"),
       "file":f"gfs.t{cycle:%H}z.pgrb2.0p25.f{lead:03d}",
       "subregion":"","leftlon":121,"rightlon":122,"toplat":-4,"bottomlat":-5,
       "lev_surface":"on","lev_2_m_above_ground":"on"}
    q.update({f"lev_{p}_mb":"on" for p in LEVELS})
    q.update({f"var_{v}":"on" for v in ("TMP","SPFH","DPT","PRES")})
    return "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?"+urllib.parse.urlencode(q)

def read_gfs(budget,cycle,valid):
    raw=budget.fetch(gfs_url(cycle,valid),4*1024**2)
    if not raw.startswith(b"GRIB") or not raw.endswith(b"7777"):
        raise ValueError("Malformed GFS GRIB")
    fields,points={},set()
    # ecCodes consumes a real file descriptor; anonymous TemporaryFile is
    # automatically removed and never enters publication or an archive.
    import tempfile
    with tempfile.TemporaryFile() as f:
        f.write(raw);f.seek(0)
        while (g:=ec.codes_grib_new_from_file(f)) is not None:
            try:
                key=key_for(g)
                if key in WANT: insert(fields,points,key,g,cycle,valid,.25)
            finally: ec.codes_release(g)
    return fields,points

def td_from_q(q,p):
    if q<=0: return None
    e=q*p/(.621981+(1-.621981)*q)
    x=math.log(e/6.112)
    return 243.5*x/(17.67-x)

def profile(fields,points):
    if len(points)!=1: raise ValueError("Fields do not share a grid point")
    sp=fields["sp",0]/100
    t,td=fields["2t",0]-273.15,fields["2d",0]-273.15
    if td>t+.5: raise ValueError("Surface dewpoint exceeds temperature")
    rows=[{"p_hpa":round(sp,2),"t_c":round(t,2),"td_c":round(min(t,td),2),"kind":"model_2m"}]
    for p in LEVELS:
        if p>=sp: continue
        if ("t",p) not in fields or ("q",p) not in fields:
            if p in CORE: raise ValueError("Missing above-ground core level")
            continue
        t=fields["t",p]-273.15
        td=td_from_q(fields["q",p],p)
        if td is not None and td>t+.5: raise ValueError("Dewpoint exceeds temperature")
        rows.append({"p_hpa":p,"t_c":round(t,2),"td_c":None if td is None else round(min(t,td),2),"kind":"isobaric"})
    if len(rows)<8 or rows[-1]["p_hpa"]>200 or sum(x["td_c"] is not None for x in rows)<7:
        raise ValueError("Insufficient resolved profile")
    return rows,tuple(points)[0]

def plot(rows,model,cycle,valid,point,path):
    # Explicit axes geometry avoids MetPy's default fixed-aspect letterbox.
    # The skew transform and logarithmic pressure coordinate are preserved.
    fig=plt.figure(figsize=(7.6,7.0),facecolor="white")
    skew=SkewT(fig,rotation=30,aspect="auto",rect=(.115,.105,.855,.755))
    p=np.array([r["p_hpa"] for r in rows])*units.hPa
    t=np.array([r["t_c"] for r in rows])*units.degC
    td=np.array([r["td_c"] if r["td_c"] is not None else np.nan for r in rows])*units.degC
    skew.ax.set_ylim(1050,100)
    skew.ax.set_xlim(-75,45)
    skew.ax.set_yticks([100,200,300,400,500,600,700,850,925,1000])
    from matplotlib.ticker import ScalarFormatter
    skew.ax.yaxis.set_major_formatter(ScalarFormatter())
    skew.ax.tick_params(axis="both",labelsize=10)
    skew.ax.grid(True,color="#94a3b8",alpha=.32,linewidth=.55)
    skew.plot_dry_adiabats(color="#a16207",alpha=.22,linewidth=.7)
    skew.plot_moist_adiabats(color="#64748b",alpha=.32,linewidth=.7)
    skew.plot_mixing_lines(color="#15803d",alpha=.23,linewidth=.65)
    skew.plot(p,t,color="#b91c1c",linewidth=2.3,label="Temperature")
    skew.plot(p,td,color="#166534",linewidth=2.3,label="Dewpoint")
    skew.ax.legend(loc="upper right",fontsize=9,framealpha=.92)
    skew.ax.set_xlabel("Temperature (°C)",fontsize=11,labelpad=5)
    skew.ax.set_ylabel("Pressure (hPa)",fontsize=11,labelpad=5)
    fig.text(.115,.966,f"WAWP  |  {MODELS[model]}  |  Model Skew-T",fontsize=15,weight="semibold",va="top")
    fig.text(.115,.921,f"Init {cycle:%d %b %H:%M} UTC   ·   Valid {valid:%d %b %H:%M} UTC",fontsize=10,va="top")
    fig.text(.115,.890,f"Grid {point[0]:.3f}°, {point[1]:.3f}°  ·  nearest point, not observed",fontsize=9,color="#475569",va="top")
    try:
        fig.canvas.draw()
        bounds=skew.ax.get_position().bounds
        if bounds[2]<.80 or bounds[3]<.72:
            raise ValueError("Unexpected Skew-T axes geometry")
        fig.savefig(path,dpi=135,facecolor="white")
        return bounds
    finally:
        plt.close(fig)

def cycles(now):
    first=now.replace(hour=now.hour//6*6,minute=0,second=0,microsecond=0)
    # Delay selection by six hours so a running model cycle is not assumed complete.
    return [first-timedelta(hours=h) for h in (6,12,18)]

def collect(output,now=None,seconds=210,slots=3):
    now=now or datetime.now(UTC)
    output=Path(output)
    if output.exists(): shutil.rmtree(output)
    output.mkdir(parents=True)
    started=time.monotonic()
    budget=Budget(seconds=seconds)
    first=now.replace(minute=0,second=0,microsecond=0)
    first+=timedelta(hours=(3-first.hour%3)%3)
    if first<now: first+=timedelta(hours=3)
    times=[first+timedelta(hours=6*i) for i in range(slots)]
    result={"schema":"titan-wawp-skewt-v1","station":"WAWP","generated_at_utc":now.isoformat(),
            "expires_at_utc":(now+timedelta(hours=12)).isoformat(),"station_lat":LAT,"station_lon":LON,
            "profiles":[],"unavailable":[]}
    chosen={}
    # First get both standard grids for the next valid time; high resolution
    # follows before optional extra lead times, with bounded runtime/bytes.
    jobs=[(model,times[0]) for model in MODELS]+[(model,valid) for valid in times[1:] for model in ("gfs","ifs-025")]
    for model,valid in jobs:
        start=budget.used
        errors=[]
        for cycle in ([chosen[model]] if model in chosen else cycles(now)):
            try:
                if model=="gfs": fields,points=read_gfs(budget,cycle,valid)
                else: fields,points=read_ifs(budget,cycle,valid,model,ecmwf_index(budget,cycle,valid,model))
                rows,point=profile(fields,points)
                name=f"{model}-{valid:%Y%m%d%H}.png"
                plot(rows,model,cycle,valid,point,output/name)
                result["profiles"].append({"model":model,"init_utc":cycle.isoformat(),"valid_utc":valid.isoformat(),
                  "grid_lat":point[0],"grid_lon":point[1],"path":name,"levels":rows,
                  "source_bytes":budget.used-start,"image_bytes":(output/name).stat().st_size,
                  "image_sha256":hashlib.sha256((output/name).read_bytes()).hexdigest()})
                chosen[model]=cycle
                print("PROFILE_OK",model,valid.isoformat(),len(rows),budget.used-start,flush=True)
                break
            except Exception as error:
                errors.append(type(error).__name__+": "+str(error)[:160])
                if time.monotonic()>=budget.deadline or budget.used>=budget.cap: break
        else:
            pass
        if not any(x["model"]==model and x["valid_utc"]==valid.isoformat() for x in result["profiles"]):
            result["unavailable"].append({"model":model,"valid_utc":valid.isoformat(),"errors":errors})
            print("PROFILE_UNAVAILABLE",model,valid.isoformat(),errors,flush=True)
    result["elapsed_seconds"]=round(time.monotonic()-started,3)
    result["source_bytes"]=budget.used
    result["image_bytes"]=sum(x["image_bytes"] for x in result["profiles"])
    (output/"manifest.json").write_text(json.dumps(result,separators=(",",":"),allow_nan=False))
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--seconds",type=int,default=210)
    p.add_argument("--slots",type=int,choices=(1,2,3),default=3)
    p.add_argument("--require-standard",action="store_true")
    p.add_argument("--require-all",action="store_true")
    args=p.parse_args()
    report=collect(args.output,seconds=args.seconds,slots=args.slots)
    print("PROFILE_SUMMARY",len(report["profiles"]),report["source_bytes"],report["image_bytes"],"elapsed_seconds",report["elapsed_seconds"],flush=True)
    if args.require_all and (len(report["profiles"])!=2*args.slots+1 or report["unavailable"]): raise SystemExit("Incomplete full-profile validation")
    if args.require_standard and not {"gfs","ifs-025"}<={r["model"] for r in report["profiles"]}: raise SystemExit(1)
