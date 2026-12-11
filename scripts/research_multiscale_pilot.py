"""B2b: bounded matched pilot; only aggregate output, no station dates in logs."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math,statistics as st,tempfile,urllib.parse as p
from pathlib import Path
import numpy as np
import eccodes as ec
from scripts.probe_public_multiscale_archives import GFS,FIELDS,request,parse_index
from scripts.repair_public_himawari_decode import decompress,header,BBOX
import scripts.research_himawari_segments as sat
from scripts.research_multiscale_manifest import digest
from scripts.research_multiscale_minute_qc import anchors,reader,required_days
from scripts.research_local_mechanisms import mean_vector
EXPECTED="1f7d1ed868e301cb74ef78a06a09f9dd224e080db8229ebcc8c192a269c14d22"
SOURCES="99f07ae10633e1113461559f2c04022c56f829af1569ea09ff2c09a5f72b682e"
CAP=1_300_000_000
M=dt.timedelta(minutes=1);H=60*M
OFFSETS=tuple(range(-120,61,10))
used=0
def get(url,limit,byte_range=None):
    global used
    if limit>CAP-used:raise ValueError("budget_exhausted")
    data,h,status=request(url,limit,byte_range);used+=len(data)
    return data,h,status
def satget(url,limit):return get(url,limit)[0]
sat.get=satget
def pick(rows):
    groups=[(lambda x:x["pair"]["year"]==2025 and x["pair"]["provenance"]=="checkpoint_legacy",3),
            (lambda x:x["pair"]["year"]==2026 and x["pair"]["provenance"]=="checkpoint_legacy",2),
            (lambda x:x["pair"]["provenance"]=="original_hourly",1)]
    out=[]
    for predicate,n in groups:
        pool=sorted([x for x in rows if predicate(x)],key=lambda x:digest(["B2b-v1",x["pair"]]))
        chosen=[];months=set()
        for x in pool:
            if x["pair"]["month"] not in months:
                chosen.append(x);months.add(x["pair"]["month"])
            if len(chosen)==n:break
        if len(chosen)!=n:raise ValueError("pilot stratum support insufficient")
        out.extend(chosen)
    return out
def cycle(t):
    latest=t-6*H
    c=latest.replace(hour=(latest.hour//6)*6,minute=0,second=0,microsecond=0)
    return c,int((t-c)/H)
def get_gfs(t):
    c,lead=cycle(t)
    date=c.strftime("%Y%m%d");clock=c.strftime("%H")
    stem=f"{GFS}/gfs.{date}/{clock}/atmos/gfs.t{clock}z.pgrb2.0p25.f{lead:03d}"
    rows=parse_index(get(stem+".idx",2_000_000)[0])
    arrays={};coords=None;units={}
    for var,lev in FIELDS+[("PRES","surface")]:
        ix=[i for i,x in enumerate(rows) if x[1:3]==(var,lev)]
        if len(ix)!=1 or ix[0]+1==len(rows):raise ValueError("inventory_field_missing_or_ambiguous")
        i=ix[0];a=rows[i][0];z=rows[i+1][0]-1;n=z-a+1
        if not 16<n<=4_000_000:raise ValueError("message_size_invalid")
        data,h,status=get(stem,n,f"bytes={a}-{z}")
        if status!=206 or not {k.lower():v for k,v in h.items()}.get("content-range","").startswith(f"bytes {a}-{z}/") or len(data)!=n or data[:4]!=b"GRIB" or data[-4:]!=b"7777" or int.from_bytes(data[8:16],"big")!=n:raise ValueError("grib_range_invalid")
        gid=ec.codes_new_from_message(data)
        try:
            if (int(ec.codes_get(gid,"dataDate")),int(ec.codes_get(gid,"dataTime")),int(ec.codes_get(gid,"validityDate")),int(ec.codes_get(gid,"validityTime")))!=(int(date),int(clock)*100,int(t.strftime("%Y%m%d")),t.hour*100):raise ValueError("gfs_clock_mismatch")
            if ec.codes_get(gid,"gridType")!="regular_ll" or any(abs(float(ec.codes_get(gid,k))-.25)>1e-6 for k in ("iDirectionIncrementInDegrees","jDirectionIncrementInDegrees")):raise ValueError("gfs_grid_mismatch")
            lat=ec.codes_get_array(gid,"latitudes");lon=(ec.codes_get_array(gid,"longitudes")+180)%360-180
            w,s,e,north=BBOX;mask=(lat>=s)&(lat<=north)&(lon>=w)&(lon<=e)
            ll=(lat[mask],lon[mask]);v=np.asarray(ec.codes_get_values(gid),float)[mask]
            if ec.codes_get(gid,"bitmapPresent"):v[v==float(ec.codes_get(gid,"missingValue"))]=np.nan
            if v.size!=525 or not np.isfinite(v).any():raise ValueError("regional_grid_invalid")
            if coords is not None and not all(np.array_equal(a,b) for a,b in zip(coords,ll)):raise ValueError("grid_order_mismatch")
            coords=ll;arrays[(var,lev)]=v;units[(var,lev)]=str(ec.codes_get(gid,"units"))
        finally:ec.codes_release(gid)
    lat,lon=coords;yy=np.unique(lat);xx=np.unique(lon)
    if len(yy)!=25 or len(xx)!=21:raise ValueError("unexpected grid axes")
    order=np.lexsort((lon,lat));shape=(25,21)
    grid=lambda k:arrays[k][order].reshape(shape)
    ps=grid(("PRES","surface"))
    if units[("PRES","surface")]!="Pa" or np.nanmin(ps)<50000 or np.nanmax(ps)>110000:raise ValueError("surface_pressure_units_or_range")
    feat={};support={}
    def put(key,v):
        f=v[np.isfinite(v)];support[key]=int(f.size)
        if f.size:feat[key]=float(f.mean())
    radius=6371000.;rad=np.deg2rad(yy);dx=np.deg2rad(.25);cos=np.cos(rad)[:,None]
    for level in (925,850,700,500):
        lev=f"{level} mb";valid=ps>=level*100
        for v in ("UGRD","VGRD","RH","SPFH","TMP","HGT"):
            put(v+"_"+str(level),np.where(valid,grid((v,lev)),np.nan))
        if any(units[(v,lev)]!="m s**-1" for v in ("UGRD","VGRD")):
            # ecCodes versions can express equivalent units differently.
            if any(units[(v,lev)] not in ("m s-1","m/s","m s**-1") for v in ("UGRD","VGRD")):raise ValueError("wind_units")
        u=np.where(valid,grid(("UGRD",lev)),np.nan);v=np.where(valid,grid(("VGRD",lev)),np.nan)
        q=np.where(valid,grid(("SPFH",lev)),np.nan)
        def conv(u,v):
            return -( (u[1:-1,2:]-u[1:-1,:-2])/(2*dx) + ((v*cos)[2:,1:-1]-(v*cos)[:-2,1:-1])/(2*dx) )/(radius*cos[1:-1])
        put("convergence_s-1_"+str(level),np.where(valid[1:-1,1:-1],conv(u,v),np.nan))
        if units[("SPFH",lev)] not in ("kg kg**-1","kg kg-1","kg/kg","1"):raise ValueError("specific_humidity_units")
        put("moisture_flux_convergence_"+str(level),np.where(valid[1:-1,1:-1],conv(q*u,q*v),np.nan))
    for var,lev in FIELDS[-4:]:put(var,grid((var,lev)))
    return dict(features=feat,support=support,fields=len(arrays),lead_h=lead,regional_array_bytes=sum(x.nbytes for x in arrays.values()),units={v+"|"+l:u for (v,l),u in units.items()})
def sat_frame(t,refs):
    date=t.strftime("%Y%m%d");clock=t.strftime("%H%M")
    bucket,base,rows,_=sat.listing(date,clock)
    platform="Himawari-8" if bucket.endswith("8") else "Himawari-9"
    key,size=rows[6]
    if not 0<size<=10_000_000:raise ValueError("segment_size")
    data=get(base+"/"+p.quote(key,safe="/"),size)[0]
    if len(data)!=size:raise ValueError("segment_length")
    raw,_=decompress(data);h=header(raw)
    if (h["segment"],h["satellite"],h["columns"],h["lines"],h["first_line"])!=(6,platform,5500,550,2751):raise ValueError("segment_geometry")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/Path(key).name.removesuffix(".bz2");path.write_bytes(raw)
        a,meta=sat.crop([path],platform,date,clock)
    ref=refs[platform]
    for k in ("latitude","longitude"):
        if not np.array_equal(a[k],ref[k],equal_nan=True):raise ValueError("reference_geolocation_mismatch")
    geo=np.isfinite(a["latitude"])&np.isfinite(a["longitude"]);v=a["brightness_temperature_k"];f=v[geo&np.isfinite(v)]
    if geo.sum()!=82490 or f.size<.95*geo.sum() or f.min()<150 or f.max()>350:raise ValueError("bt_coverage_or_range")
    out=dict(bt_mean_K=float(f.mean()),bt_min_K=float(f.min()),bt_p10_K=float(np.percentile(f,10)),cold_fraction_235K=float(np.mean(f<235)),cold_fraction_210K=float(np.mean(f<210)))
    return dict(features=out,platform=platform,pixels=int(f.size),scan_end=dt.datetime.fromisoformat(meta["end_time"]),regional_array_bytes=sum(x.nbytes for x in a.values()))
def local_features(t,days):
    def get(m,f):
        x=t+m*M;rr,_,why=days[x.date()]
        return rr.get(x.hour*60+x.minute,{}).get(f)
    out={}
    for off in (-60,0,30,60):
        for f in ("QNH","T","Td","RH","WS"):
            a,b=get(off-30,f),get(off,f)
            if a is not None and b is not None:out[f+"_delta30_at_"+str(off)]=b-a
        a,b=mean_vector(get,off-30,5),mean_vector(get,off,5)
        if a is not None and b is not None:out["wind_vector_delta30_at_"+str(off)]=math.hypot(b[0]-a[0],b[1]-a[1])
    return out
def paired(rows):
    vals=co.defaultdict(list)
    for e,c in rows:
        for k in e.keys()&c.keys():vals[k].append(e[k]-c[k])
    return {k:dict(n=len(v),median_event_minus_control=st.median(v)) for k,v in sorted(vals.items())}
def main():
    p=argparse.ArgumentParser()
    for k in ("eligible","reference","drive","release","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();private=json.loads(a.eligible.read_text())
    if digest(private)!=EXPECTED or digest(private["minute_sources"])!=SOURCES or len(private["eligible"])!=24:raise ValueError("eligible manifest drift")
    pilot=pick(private["eligible"]);days,_,sources=reader(a.drive,a.release,required_days([x["pair"] for x in pilot]))
    source_map={x[0]:x for x in private["minute_sources"]}
    if any(source_map.get(x[0])!=x for x in sources) or len(sources)!=len(days):raise ValueError("selected minute source drift")
    refs={}
    for platform,date in (("Himawari-8","20251015"),("Himawari-9","20260415")):
        with np.load(a.reference/f"{date}_himawari.npz",allow_pickle=False) as f:refs[platform]={k:f[k] for k in ("latitude","longitude")}
    errors=co.Counter();coverage=co.Counter();platforms=co.Counter();leads=co.Counter();per_offset=co.Counter();gfs_pairs=[];sat_pairs=co.defaultdict(list);local_pairs=[];complete=0;raw_bytes=0;min_pixels=82490;support_min={};gfs_units=None
    for i,x in enumerate(pilot):
        members=[]
        for role,t in zip(("event","control"),anchors(x["pair"])):
            g=None;frames={};local=local_features(t,days)
            try:
                g=get_gfs(t);coverage["gfs_success"]+=1;leads[str(g["lead_h"])]+=1;raw_bytes+=g["regional_array_bytes"]
                if gfs_units is None:gfs_units=g["units"]
                elif gfs_units!=g["units"]:raise ValueError("gfs_unit_drift")
                for k,n in g["support"].items():support_min[k]=min(support_min.get(k,n),n)
            except Exception as ex:
                g=None;errors["gfs|"+type(ex).__name__]+=1
            for off in OFFSETS:
                if used>=CAP-10_000_000:errors["satellite|budget_stop"]+=1;continue
                try:
                    s=sat_frame(t+off*M,refs);frames[off]=s;coverage["sat_success"]+=1;platforms[s["platform"]]+=1;per_offset[str(off)]+=1
                    min_pixels=min(min_pixels,s["pixels"]);raw_bytes+=s["regional_array_bytes"]
                    if s["scan_end"]+20*M<=t:coverage["sat_available_under_20min_assumption"]+=1
                except Exception as ex:errors["satellite|"+type(ex).__name__]+=1
            members.append((g,frames,local))
            print(json.dumps(dict(pilot_case=i+1,role=role,gfs_ok=g is not None,satellite_frames=len(frames),transfer_bytes=used)),flush=True)
        (eg,es,el),(cg,cs,cl)=members;local_pairs.append((el,cl))
        if eg is not None and cg is not None:gfs_pairs.append((eg["features"],cg["features"]))
        for off in es.keys()&cs.keys():sat_pairs[str(off)].append((es[off]["features"],cs[off]["features"]))
        if eg is not None and cg is not None and len(es)==len(cs)==len(OFFSETS):complete+=1
    status="pilot_pass" if complete>=5 else "incomplete_pilot"
    report=dict(schema="wawp-phase5r4b2b-pilot-v1",status=status,eligible_digest=EXPECTED,pilot_digest=digest(pilot),pairs=6,complete_pairs=complete,minimum_complete_pairs=5,planned_gfs=12,planned_satellite=12*len(OFFSETS),coverage=dict(coverage),errors=dict(errors),platforms=dict(platforms),gfs_leads=dict(leads),satellite_by_offset=dict(per_offset),minimum_satellite_finite_pixels=min_pixels if coverage["sat_success"] else None,minimum_gfs_feature_support=support_min,gfs_units=gfs_units,transfer_bytes=used,budget_bytes=CAP,processed_regional_array_bytes_uncompressed=raw_bytes,paired_gfs=paired(gfs_pairs),paired_satellite={k:paired(v) for k,v in sorted(sat_pairs.items(),key=lambda x:int(x[0]))},paired_local=paired(local_pairs),notes=["Six fixed pairs: three 2025 legacy, two 2026 legacy, one original; distinct months per stratum. Pilot not representative or powered for inference. No replacement.","GFS cycle at least 6h prior to hourly anchor, lead 6-11h, valid at anchor; hypothetical receipt only. Surface-pressure mask and centered spherical derivatives; no vertically integrated moisture convergence claim.","Satellite nominal offsets -120..+60 in 10min steps, scan end plus 20min assumed latency counts only; post-anchor frames diagnostic, not predictors. No historical receipt proof.","Regional whole-domain cold fraction is not rainfall or cloud-top height; local endpoints hourly-anchor aligned. Differences are descriptive pilot medians with feature-specific n, no skill or causal inference. No private dates or numerical series exported."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("paired_gfs","paired_satellite","paired_local","gfs_units")},allow_nan=False),flush=True)
    if status!="pilot_pass":raise SystemExit(1)
if __name__=="__main__":main()
