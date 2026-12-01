"""Isolated Met Office global deterministic pilot; no production writes.

Public archive attribution: British Crown copyright, Met Office, CC BY-SA.
https://registry.opendata.aws/met-office-global-deterministic/
"""
from __future__ import annotations
import argparse, hashlib, json, re, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = "https://met-office-atmospheric-model-data.s3.eu-west-2.amazonaws.com/"
PREFIX = "global-deterministic-10km/"
DOMAIN = (120.5, 123.5, -6.0, -3.0)
CAP = 180_000_000
MAX_FILE = 55_000_000
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
RUN_RE = re.compile(r"(\d{8}T\d{2}(?:\d{2})?Z)")
FILE_RE = re.compile(r"^(\d{8}T\d{2}(?:\d{2})?Z)-PT(\d+)H(\d+)M-(.+)\.nc$")
ATTRIBUTION = "British Crown copyright, Met Office; CC BY-SA; source: AWS Open Data"
def utcnow(): return datetime.now(timezone.utc)
def stamp(s):
    return datetime.strptime(s, "%Y%m%dT%H%MZ" if len(s)==14 else "%Y%m%dT%HZ").replace(tzinfo=timezone.utc)
def request(url, limit, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent":"TITAN-UKMO-native-pilot/1.0","Accept-Encoding":"identity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if urllib.parse.urlsplit(r.geturl()).hostname != urllib.parse.urlsplit(ROOT).hostname: raise ValueError("unexpected host")
        body=r.read(limit+1)
        if len(body)>limit: raise ValueError("download bound exceeded")
        return body
def list_objects(prefix, delimiter=None, max_keys=1000):
    q={"list-type":"2","prefix":prefix,"max-keys":str(max_keys)}
    if delimiter: q["delimiter"]=delimiter
    root=ET.fromstring(request(ROOT+"?"+urllib.parse.urlencode(q),4_000_000,25))
    return [x.findtext("s:Prefix",namespaces=NS) for x in root.findall("s:CommonPrefixes",NS)], [
        {"key":x.findtext("s:Key",namespaces=NS),"bytes":int(x.findtext("s:Size",namespaces=NS))}
        for x in root.findall("s:Contents",NS)],root.findtext("s:IsTruncated",namespaces=NS)=="true"
def parse_file(key, cycle):
    m=FILE_RE.fullmatch(key.rsplit("/",1)[-1])
    if not m: return None
    valid=stamp(m[1]); lead=int(m[2])+int(m[3])/60
    if valid!=cycle+timedelta(hours=lead): return None
    return {"parameter":m[4],"valid_utc":valid.isoformat(),"lead_hours":lead}
def discover(now):
    # Only list recent date prefixes; no bucket-wide scan or fabricated object keys.
    candidates=[]
    for delta in range(3):
        day=(now-timedelta(days=delta)).strftime("%Y%m%d")
        prefixes,_,truncated=list_objects(PREFIX+day,"/")
        if truncated: raise ValueError("run directory listing truncated")
        for p in prefixes:
            m=RUN_RE.search(p)
            if m and stamp(m[1])<=now: candidates.append((stamp(m[1]),p))
    if not candidates:
        prefixes,objects,truncated=list_objects(PREFIX,"/",20)
        raise ValueError("No recent matching run directory; sample prefixes="+str(prefixes[:6])+" truncated="+str(truncated))
    return sorted(set(candidates),reverse=True)
# Exact provider parameter name families, checked against actual listing and CF metadata.
RULES = {
    # Met Office global deterministic screen level is 1.5 m, not 2 m.
    "temperature_1p5m": (r"temperature_at_screen_level", {"air_temperature"}),
    "temperature_2m": (r"(?:air_)?temperature(?:_at_2m|_at_2_metres|_on_height_levels|_2m)", {"air_temperature"}),
    "mslp": (r"(?:air_pressure_at_mean_sea_level|mean_sea_level_pressure|pressure_at_mean_sea_level|mslp)", {"air_pressure_at_mean_sea_level","air_pressure_at_sea_level"}),
    "u10": (r"(?:eastward_wind|x_wind|u_wind)(?:_at_10m|_on_height_levels|_10m)", {"eastward_wind"}),
    "v10": (r"(?:northward_wind|y_wind|v_wind)(?:_at_10m|_on_height_levels|_10m)", {"northward_wind"}),
    "rain": (r"(?:precipitation_amount|lwe_thickness_of_precipitation_amount|rainfall_amount|total_precipitation)(?:_.*)?", {"precipitation_amount","lwe_thickness_of_precipitation_amount","rainfall_amount","lwe_thickness_of_rainfall_amount"}),
    "rh850": (r"(?:relative_humidity_on_pressure_levels|relative_humidity_at_pressure_levels)", {"relative_humidity"}),
}
def choose(objects,cycle):
    parsed=[]
    for obj in objects:
        p=parse_file(obj["key"],cycle)
        if p: parsed.append({**obj,**p})
    chosen={}
    for label,(pattern,_) in RULES.items():
        hits=[o for o in parsed if re.fullmatch(pattern,o["parameter"],re.I) and 0<o["bytes"]<=MAX_FILE]
        if hits: chosen[label]=min(hits,key=lambda o:o["bytes"])
    return chosen,parsed
def coord(ds, standard, names):
    hits=[k for k in ds.coords if ds[k].attrs.get("standard_name")==standard or k.lower() in names]
    if len(hits)!=1: raise ValueError("ambiguous/missing "+standard+" coordinate: "+str(hits))
    return hits[0]
def crop(ds,label,meta,cycle):
    import numpy as np
    lat=coord(ds,"latitude",{"latitude","lat"});lon=coord(ds,"longitude",{"longitude","lon"})
    if ds[lat].ndim!=1 or ds[lon].ndim!=1: raise ValueError("unsupported nonrectilinear grid")
    x=(ds[lon].values+180)%360-180;y=ds[lat].values
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)): raise ValueError("invalid coordinates")
    if not (0.06<=np.median(np.abs(np.diff(y)))<=0.2 and 0.06<=np.median(np.abs(np.diff(x)[np.abs(np.diff(x))<1]))<=0.2): raise ValueError("unexpected global spacing")
    xx=np.flatnonzero((x>=DOMAIN[0])&(x<=DOMAIN[1]));yy=np.flatnonzero((y>=DOMAIN[2])&(y<=DOMAIN[3]))
    if min(len(xx),len(yy))<15: raise ValueError("insufficient Kolaka coverage")
    _,standards=RULES[label]
    possible=[k for k in ds.data_vars if lat in ds[k].dims and lon in ds[k].dims and (ds[k].attrs.get("standard_name") in standards or k in standards)]
    if len(possible)!=1: raise ValueError("CF variable not uniquely identified: "+str(possible))
    da=ds[possible[0]]
    # Verify actual file time and reference time whenever present. A valid-time
    # coordinate is mandatory; filename cycle alone is labeled if CF reference is absent.
    expected=np.datetime64(meta["valid_utc"].replace("+00:00",""),"s")
    times=[k for k in ds.variables if k=="time" or ds[k].attrs.get("standard_name")=="time"]
    if not any(np.issubdtype(ds[k].dtype,np.datetime64) and np.any(ds[k].values.astype("datetime64[s]")==expected) for k in times): raise ValueError("missing/mismatched CF valid time")
    refs=[k for k in ds.variables if k=="forecast_reference_time" or ds[k].attrs.get("standard_name")=="forecast_reference_time"]
    if refs and not any(np.issubdtype(ds[k].dtype,np.datetime64) and np.any(ds[k].values.astype("datetime64[s]")==np.datetime64(cycle.replace(tzinfo=None),"s")) for k in refs): raise ValueError("CF reference time mismatch")
    bounds={}
    for k in times:
        b=ds[k].attrs.get("bounds")
        if b and b in ds.variables: bounds[k]=str(ds[b].values.tolist())
    for d in list(da.dims):
        if d in (lat,lon): continue
        c=da.coords.get(d)
        if d in times and c is not None:
            match=np.flatnonzero(c.values.astype("datetime64[s]")==expected)
            if len(match)!=1: raise ValueError("ambiguous time slice")
            da=da.isel({d:int(match[0])})
        elif c is not None and (c.attrs.get("standard_name") in ("height","air_pressure") or d.lower() in ("height","pressure","pressure_level","level")):
            target=850 if label=="rh850" else 1.5 if label=="temperature_1p5m" else 2 if label=="temperature_2m" else 10 if label in ("u10","v10") else None
            vals=np.asarray(c.values,float);units=c.attrs.get("units","")
            if label=="rh850" and units=="Pa": vals=vals/100
            if target is None or (label=="rh850" and units not in ("Pa","hPa","mbar")) or (label!="rh850" and units not in ("m","metre","meters")): raise ValueError("unverified level units/target")
            match=np.flatnonzero(np.isclose(vals,target,rtol=0,atol=.01))
            if len(match)!=1: raise ValueError("exact level unavailable")
            da=da.isel({d:int(match[0])})
        elif da.sizes[d]==1: da=da.isel({d:0})
        else: raise ValueError("unexpected dimension "+d)
    # Never infer a level from a generic height/pressure filename if no exact
    # level coordinate was used (scalar CF height coordinates are also checked).
    target={"temperature_1p5m":1.5,"temperature_2m":2,"u10":10,"v10":10,"rh850":850}.get(label)
    if target is not None:
        levels=[]
        for k,c in da.coords.items():
            if c.ndim!=0: continue
            standard=c.attrs.get("standard_name");unit=c.attrs.get("units","")
            if label=="rh850" and (standard=="air_pressure" or k.lower() in ("pressure","pressure_level")) and unit in ("Pa","hPa","mbar"):
                levels.append(float(c)/(100 if unit=="Pa" else 1))
            elif label!="rh850" and (standard=="height" or k.lower()=="height") and unit in ("m","metre","meters"): levels.append(float(c))
        if not any(abs(v-target)<.01 for v in levels): raise ValueError("exact scalar level not established")
    units=da.attrs.get("units","")
    accepted={"temperature_1p5m":{"K","kelvin","degC","degree_Celsius"},"temperature_2m":{"K","kelvin","degC","degree_Celsius"},"mslp":{"Pa","hPa"},"u10":{"m s-1","m/s","m s**-1"},"v10":{"m s-1","m/s","m s**-1"},"rain":{"kg m-2","kg m**-2","mm","m"},"rh850":{"%","1"}}[label]
    if units not in accepted: raise ValueError("unrecognized native units "+repr(units))
    if label=="rain" and not bounds: raise ValueError("precipitation accumulation bounds absent; no rainfall map")
    a=np.asarray(da.isel({lat:yy,lon:xx}).transpose(lat,lon).values,float)
    x=x[xx];y=y[yy];ix=np.argsort(x);iy=np.argsort(y);a=a[np.ix_(iy,ix)];x=x[ix];y=y[iy]
    if not np.isfinite(a).any(): raise ValueError("no finite regional data")
    if label=="rain" and np.nanmin(a)<0: raise ValueError("negative precipitation")
    if label in ("temperature_1p5m","temperature_2m") and units in ("K","kelvin"): a-=273.15;units="degC"
    if label=="mslp" and units=="Pa": a/=100;units="hPa"
    if label=="rain" and units=="m": a*=1000;units="mm"
    if label=="rain" and units in ("kg m-2","kg m**-2"): units="mm water equivalent"
    if label=="rh850" and units=="1": a*=100;units="%"
    return x,y,a,{"variable":possible[0],"vertical_level":target,"vertical_units":("hPa" if label=="rh850" else "m") if target is not None else None,"native_units":da.attrs.get("units"),"display_units":units,"time_bounds":bounds,"cell_methods":da.attrs.get("cell_methods"),"cf_cycle_verified":bool(refs),"shape":list(a.shape),"finite_fraction":float(np.isfinite(a).mean()),"minimum":float(np.nanmin(a)),"maximum":float(np.nanmax(a))}
def render(out,label,x,y,a,detail,meta,cycle):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(7.5,6),layout="constrained")
    cm="Blues" if label=="rain" else "viridis"
    mesh=ax.pcolormesh(x,y,a,shading="nearest",cmap=cm)
    ax.scatter(121.536,-4.263,marker="+",s=100,color="red",label="WAWP")
    ax.set(xlabel="Longitude (°E)",ylabel="Latitude (°)",xlim=DOMAIN[:2],ylim=DOMAIN[2:],aspect="equal")
    ax.legend(loc="upper right");fig.colorbar(mesh,ax=ax,label=detail["display_units"])
    ax.set_title(f"UKMO 10 km experimental | {label}\nInit {cycle:%Y-%m-%d %H:%M} UTC | valid {meta['valid_utc'][:16]} UTC")
    fig.text(.02,.01,ATTRIBUTION,fontsize=7)
    fig.savefig(out/f"{label}.png",dpi=150);plt.close(fig)
def main():
    import numpy as np
    import xarray as xr
    p=argparse.ArgumentParser();p.add_argument("--out",default="artifacts/ukmo-pilot");args=p.parse_args()
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    report={"schema":"ukmo-isolated-native-pilot-v1","source":ROOT,"attribution":ATTRIBUTION,"started_utc":utcnow().isoformat(),"domain":DOMAIN,"cap_bytes":CAP,"downloaded_bytes":0,"fields":{},"attempts":[],"production_changed":False}
    start=time.monotonic()
    try:
        now=utcnow();runs=discover(now);report["recent_cycles"]=[c.isoformat() for c,_ in runs]
        selection=None
        for cycle,prefix in runs[:4]:
            lead=max(6,int(np.ceil((now-cycle).total_seconds()/3600/3)*3)+3)
            if lead>48:continue
            valid=cycle+timedelta(hours=lead)
            for fmt in ("%Y%m%dT%H%MZ","%Y%m%dT%HZ"):
                _,objects,truncated=list_objects(prefix+valid.strftime(fmt))
                chosen,parsed=choose(objects,cycle)
                report["attempts"].append({"cycle":cycle.isoformat(),"valid":valid.isoformat(),"prefix":prefix,"objects":len(objects),"truncated":truncated,"parameters":[x["parameter"] for x in parsed][:100],"matches":list(chosen)})
                if chosen and not truncated: selection=(cycle,chosen);break
            if selection:break
        if not selection: raise ValueError("no bounded matching native fields discovered")
        cycle,chosen=selection;report["selected_cycle"]=cycle.isoformat()
        for label,meta in chosen.items():
            if report["downloaded_bytes"]+meta["bytes"]>CAP:report["fields"][label]={"status":"skipped_budget",**meta};continue
            report["downloaded_bytes"]+=meta["bytes"]
            result={**meta,"status":"unavailable"}
            try:
                body=request(ROOT+urllib.parse.quote(meta["key"],safe="/"),meta["bytes"])
                if len(body)!=meta["bytes"]:raise ValueError("source size mismatch")
                result["sha256"]=hashlib.sha256(body).hexdigest()
                temp=out/"source.tmp.nc";temp.write_bytes(body);del body
                try:
                    with xr.open_dataset(temp,engine="netcdf4",decode_timedelta=True) as ds:
                        # Record metadata even when validation fails, without reading full grids.
                        result["native_metadata"]={k:{"dims":list(v.dims),"shape":list(v.shape),"attrs":{str(n):str(w)[:300] for n,w in v.attrs.items()},**({"scalar":str(v.values)} if v.ndim==0 else {})} for k,v in ds.variables.items()}
                        x,y,a,detail=crop(ds,label,meta,cycle)
                    np.savez_compressed(out/f"{label}.npz",latitude=y,longitude=x,values=a)
                    render(out,label,x,y,a,detail,meta,cycle)
                    result.update(detail,status="passed")
                finally: temp.unlink(missing_ok=True)
            except Exception as e:result["reason"]=str(e)[:500]
            report["fields"][label]=result
            print("UKMO_PILOT_FIELD",json.dumps({"field":label,**result}),flush=True)
        report["passed"]=any(f["status"]=="passed" for f in report["fields"].values())
    except Exception as e:report["passed"]=False;report["error"]=str(e)[:500]
    finally:
        report["elapsed_seconds"]=round(time.monotonic()-start,2)
        (out/"report.json").write_text(json.dumps(report,indent=2))
        print("UKMO_PILOT_RESULT",json.dumps(report),flush=True)
    return 0 if report["passed"] else 1
if __name__=="__main__": raise SystemExit(main())
