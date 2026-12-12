"""R4a synthetic-only integrated feature contracts. No real extraction entrypoint."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,json,math
from pathlib import Path
import numpy as np
from scripts.research_spherical_ops import paired_mean,convergence
from scripts.research_multiscale_inference import FEATURES,opaque,summary
from scripts.research_satellite_method import geometry,metrics,HEIGHTS,RADII
from scripts.research_multiscale_manifest import digest
ARP=(-4.344988888888889,121.522175)
REAL_ELIGIBLE="1f7d1ed868e301cb74ef78a06a09f9dd224e080db8229ebcc8c192a269c14d22"
REAL_SOURCES="99f07ae10633e1113461559f2c04022c56f829af1569ea09ff2c09a5f72b682e"
REAL_PILOT="36ec8c92cd90b2d3bfbaceeb1fbdc37b9e9727c587682eee700ada34fb57555b"
PROTOCOL_SHA="c3db68cf8be5850104e3adadf3864a5ddf1a27ef5237eb1289eb13959984cad6"
def pick(rows):
    # Preserve B2b selection exactly; regression test compares original source.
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
def verify_synthetic_manifest(manifest,expected,sources,pilot_digest,requested):
    # Real manifest deliberately not accepted; eventual R4b requires separate authorized adapter.
    if manifest.get("synthetic") is not True or expected==REAL_ELIGIBLE:raise ValueError("real manifest disabled")
    if digest(manifest)!=expected or digest(manifest["minute_sources"])!=sources:raise ValueError("manifest/source digest mismatch")
    rows=manifest["eligible"]
    if len(rows)!=24 or len({digest(x["pair"]) for x in rows})!=24:raise ValueError("eligible membership")
    strata=co.Counter((x["pair"]["year"],x["pair"]["provenance"]) for x in rows)
    if strata!={(2025,"checkpoint_legacy"):20,(2026,"checkpoint_legacy"):3,(2026,"original_hourly"):1}:raise ValueError("eligible strata")
    selected=pick(rows)
    if digest(selected)!=pilot_digest:raise ValueError("pilot digest mismatch")
    if digest(requested)!=pilot_digest or requested!=selected:raise ValueError("pilot identity/order mismatch")
    if len(selected)!=6:raise ValueError("pilot size")
    return selected
def coastal_features(e,c,station):
    # Adapter contract: arrays already decoded, canonical axes, SI units verified upstream.
    if not all(x.get("synthetic") is True for x in (e,c)):raise ValueError("real data disabled")
    return _coastal_calculations(e,c,station)
def _coastal_calculations(e,c,station):
    """Pure numerical kernel; caller must enforce input provenance and authorization."""
    lat=np.asarray(e["lat"],float);lon=np.asarray(e["lon"],float)
    if not np.array_equal(lat,c["lat"]) or not np.array_equal(lon,c["lon"]):raise ValueError("paired axes mismatch")
    if not np.array_equal(lat,np.arange(-6,.01,.25)) or not np.array_equal(lon,np.arange(119,124.01,.25)):raise ValueError("regional grid contract")
    if e["lead_h"]!=c["lead_h"] or e["lead_h"] not in range(6,12):raise ValueError("paired GFS lead mismatch")
    if e["units"]!=c["units"]:raise ValueError("paired units mismatch")
    units={"ps":"Pa","q700":"kg/kg","t700":"K","omega700":"Pa/s","omega500":"Pa/s","u850":"m/s","v850":"m/s","u500":"m/s","v500":"m/s"}
    if e["units"]!=units:raise ValueError("GFS units contract")
    y,x=np.meshgrid(lat,lon,indexing="ij")
    box=(abs(y-station[0])<=1)&(abs(x-station[1])<=1)
    def arr(case,k):
        a=np.asarray(case["fields"][k],float)
        if a.shape!=y.shape:raise ValueError("GFS field shape")
        return a
    def mask(case,level):
        ps=arr(case,"ps")
        if not np.isfinite(ps).all() or (ps<50000).any() or (ps>110000).any():raise ValueError("surface pressure range")
        return ps>=level*100
    def q(case):
        a=arr(case,"q700")
        if np.any(np.isfinite(a)&((a<0)|(a>.04))):raise ValueError("q range")
        return a
    def deficit(case):
        t=arr(case,"t700");tc=t-273.15
        if np.any(np.isfinite(t)&((t<200)|(t>330))):raise ValueError("temperature range")
        es=611.2*np.exp(17.67*tc/(tc+243.5))
        qs=.622*es/(70000-.378*es)
        return (qs-q(case))*1000
    def shear(case):
        return np.hypot(arr(case,"u500")-arr(case,"u850"),arr(case,"v500")-arr(case,"v850"))
    def pair(a,b,level):
        m=box&mask(e,level)&mask(c,level)
        av,bv,n=paired_mean(a,b,lat,m)
        minimum=math.ceil(.75*int(box.sum()))
        return dict(event=av if n>=minimum else None,control=bv if n>=minimum else None,support=n,domain_nodes=int(box.sum()),reason=None if n>=minimum else "coverage_failed")
    out={"q700_coastal_gkg":pair(q(e)*1000,q(c)*1000,700),
         "q700_saturation_deficit_gkg":pair(deficit(e),deficit(c),700),
         "omega700_Pas":pair(arr(e,"omega700"),arr(c,"omega700"),700),
         "omega500_Pas":pair(arr(e,"omega500"),arr(c,"omega500"),500),
         "shear850_500_ms":pair(shear(e),shear(c),850)}
    # Compute convergence on full regional stencil, then subset common coastal support.
    a=convergence(arr(e,"u850"),arr(e,"v850"),lat,lon,mask(e,850))
    b=convergence(arr(c,"u850"),arr(c,"v850"),lat,lon,mask(c,850))
    av,bv,n=paired_mean(a,b,lat[1:-1],box[1:-1,1:-1])
    domain=int(box[1:-1,1:-1].sum());ok=n>=math.ceil(.75*domain)
    out["convergence850_s-1"]=dict(event=av if ok else None,control=bv if ok else None,support=n,domain_nodes=domain,reason=None if ok else "coverage_failed")
    return out
def thermo(t,td,p):
    """Bolton theta-e with water saturation, station pressure hPa, Celsius inputs."""
    if not all(math.isfinite(x) for x in (t,td,p)) or not -50<=td<=t<=65 or not 800<=p<=1100:raise ValueError("surface thermodynamic range")
    tk=t+273.15;tdk=td+273.15
    e=6.112*math.exp(17.67*td/(td+243.5));es=6.112*math.exp(17.67*t/(t+243.5))
    r=.622*e/(p-e);q=r/(1+r)
    tl=1/(1/(tdk-56)+math.log(tk/tdk)/800)+56
    theta_l=tk*(1000/(p-e))**.2854*(tk/tl)**(.28*r)
    thetae=theta_l*math.exp((3036/tl-1.78)*r*(1+.448*r))
    return dict(thetae_K=thetae,q_gkg=q*1000,vpd_hPa=es-e)
def station_pressure(row,metadata):
    if metadata.get("synthetic") is not True or not metadata.get("pressure_verified"):return None
    if metadata.get("pressure_kind")=="QFE":return row.get("QFE")
    if metadata.get("pressure_kind")=="QNH_ISA":
        h=metadata.get("barometer_elevation_m")
        if h is None or not math.isfinite(h) or not -100<=h<=1000:return None
        if row.get("QNH") is None:return None
        return row["QNH"]*(1-.0065*h/288.15)**(9.80665/(287.05287*.0065))
    return None
def surface(case,metadata):
    if case.get("synthetic") is not True:raise ValueError("real data disabled")
    out={}
    for label,a,b in (("pre30",-30,0),("post30",0,30),("post10",0,10)):
        x=case["rows"].get(a);y=case["rows"].get(b)
        if x is None or y is None:continue
        for f in ("T","Td","QNH"):
            if x.get(f) is not None and y.get(f) is not None:out[f+"_"+label]=y[f]-x[f]
        px,py=station_pressure(x,metadata),station_pressure(y,metadata)
        if px is not None and py is not None and all(z.get(f) is not None for z in (x,y) for f in ("T","Td")):
            tx,ty=thermo(x["T"],x["Td"],px),thermo(y["T"],y["Td"],py)
            for k in tx:out[k+"_"+label]=ty[k]-tx[k]
        if all(z.get(f) is not None for z in (x,y) for f in ("u_kt","v_kt")):
            out["wind_vector_change_kt_"+label]=math.hypot(y["u_kt"]-x["u_kt"],y["v_kt"]-x["v_kt"])
    return out
def satellite_pair(e,c,station):
    # Primary frames only. Synthetic geometry exercises same metrics as R2b.
    vals={};secondary={};reason={}
    for off in (-90,-30):
        a=e.get(off);b=c.get(off)
        if a is None or b is None:reason[off]="missing_frame";continue
        for f in (a,b):
            if f.get("synthetic") is not True:raise ValueError("real data disabled")
        if any(f["nominal_offset"]!=off or not off-2<=f["scan_start_offset"]<=f["scan_end_offset"]<=off+12 or off+30>0 or f["scan_end_offset"]>0 for f in (a,b)):
            reason[off]="timing_failed";continue
        if any(not np.array_equal(a[k],b[k]) for k in ("lat","lon","area")):raise ValueError("satellite paired geometry mismatch")
        la,lo,w=[np.asarray(a[k],float) for k in ("lat","lon","area")]
        aa,bb=[np.asarray(f["bt"],float) for f in (a,b)]
        if la.ndim!=1 or any(z.shape!=la.shape for z in (lo,w,aa,bb)):raise ValueError("satellite arrays")
        # R2b regional gate is all-finite; do not let unequal masks alter percentile comparisons.
        if not all(np.isfinite(z).all() for z in (la,lo,w,aa,bb)) or np.any(w<=0) or np.any((aa<150)|(aa>350)|(bb<150)|(bb>350)):
            reason[off]="coverage_failed";continue
        for h in HEIGHTS:
            d,_=geometry(la,lo,140.7,station,h)
            ma,mb=metrics(aa,w,d),metrics(bb,w,d)
            if any(not .85<=m[str(rad)]["native_pixel_area_km2"]/(np.pi*rad**2)<=1.15 for m in (ma,mb) for rad in RADII):
                reason[off]="coverage_failed";break
            vals[(off,h)]=(ma["50"]["p10_K"],mb["50"]["p10_K"])
            secondary[(off,h)]=(ma,mb)
        if off in reason:
            for h in HEIGHTS:vals.pop((off,h),None);secondary.pop((off,h),None)
    def rec(v,r):return dict(event=v[0] if v else None,control=v[1] if v else None,reason=None if v else r)
    h1=rec(vals.get((-30,0)),reason.get(-30,"missing_frame"))
    v0,v1=vals.get((-90,0)),vals.get((-30,0))
    h2=rec((v1[0]-v0[0],v1[1]-v0[1]) if v0 and v1 else None,reason.get(-90,reason.get(-30,"missing_frame")))
    sens={}
    for h in HEIGHTS:
        v0,v1=vals.get((-90,h)),vals.get((-30,h))
        if v0 and v1:sens[str(h)]=dict(event_delta_K=v1[0]-v0[0],control_delta_K=v1[1]-v0[1],paired_delta_K=(v1[0]-v0[0])-(v1[1]-v0[1]))
    return h1,h2,sens
def fixture_manifest():
    rows=[]
    for i in range(24):
        year=2025 if i<20 else 2026;month=i%12+1
        src="original_hourly" if i==23 else "checkpoint_legacy"
        rows.append(dict(pair=dict(year=year,month=month,provenance=src,synthetic_id="fixture-"+str(i)),candidate_onset_offset_min=15))
    return dict(schema="R4a-artificial-manifest",synthetic=True,minute_sources=[["artificial","source","only"]],eligible=rows)
def fixture_provider(pair,role):
    # No sockets, files, credentials, real dates, or archives.
    lat=np.arange(-6,.01,.25);lon=np.arange(119,124.01,.25);y,x=np.meshgrid(lat,lon,indexing="ij")
    event=role=="event";z=lambda v:np.full(y.shape,v,float)
    fields=dict(ps=z(101000),q700=z(.0075 if event else .007),t700=z(282),omega700=z(-.10 if event else -.02),omega500=z(-.05),u850=z(2),v850=z(1),u500=z(7 if event else 5),v500=z(3))
    # Force an unequal terrain mask on one coastal node.
    if event:fields["ps"][6,10]=82000
    units={"ps":"Pa","q700":"kg/kg","t700":"K","omega700":"Pa/s","omega500":"Pa/s","u850":"m/s","v850":"m/s","u500":"m/s","v500":"m/s"}
    gfs=dict(synthetic=True,lat=lat,lon=lon,lead_h=8,units=units,fields=fields)
    sy,sx=np.meshgrid(np.arange(ARP[0]-1.8,ARP[0]+1.801,.025),np.arange(ARP[1]-1.8,ARP[1]+1.801,.025),indexing="ij")
    la,lo=sy.ravel(),sx.ravel();area=(111.195*.025)**2*np.cos(np.deg2rad(la))
    frames={}
    for off in (-90,-30):
        bt=260+8*np.sin((la-ARP[0])*3)+5*np.cos((lo-ARP[1])*3)
        if event:bt=bt-3-(2 if off==-30 else 0)
        frames[off]=dict(synthetic=True,nominal_offset=off,scan_start_offset=off+5.1,scan_end_offset=off+6.1,lat=la,lon=lo,area=area,bt=bt)
    rows={}
    for m in (-30,0,10,30):
        a=0 if m<=0 or not event else m/30
        rows[m]=dict(T=29-2.5*a,Td=24-.5*a,QNH=1010+.3*a,QFE=1008.6+.3*a,u_kt=2+2*a,v_kt=1-a)
    return dict(gfs=gfs,sat=frames,local=dict(synthetic=True,rows=rows))
def run_pilot(manifest,expected,sources,pilot_digest,requested,provider,metadata):
    selected=verify_synthetic_manifest(manifest,expected,sources,pilot_digest,requested)
    key=b"r4a synthetic-only hmac test secret"
    rows=[];secondary=[];calls=0
    for x in selected:
        p=x["pair"];e=provider(p,"event");c=provider(p,"control");calls+=2
        g=coastal_features(e["gfs"],c["gfs"],ARP)
        h1,h2,sens=satellite_pair(e["sat"],c["sat"],ARP)
        a,b=surface(e["local"],metadata),surface(c["local"],metadata)
        av,bv=a.get("thetae_K_post30"),b.get("thetae_K_post30")
        h4=dict(event=av,control=bv,reason=None if av is not None and bv is not None else "metadata_unverified")
        h3={k:g["q700_coastal_gkg"][k] for k in ("event","control","reason")}
        rows.append(dict(pair_id=opaque(key,"pair",digest(p)),cohort="pilot_6",month_id=opaque(key,"month",str(p["year"])+"|"+str(p["month"])),year=p["year"],provenance=p["provenance"],features=dict(zip(FEATURES,(h1,h2,h3,h4))),synthetic=True))
        secondary.append(dict(gfs=g,parallax=sens,local_event=a,local_control=b))
    return rows,secondary,calls
def main():
    p=argparse.ArgumentParser();p.add_argument("--protocol",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if hashlib.sha256(a.protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("R3 candidate protocol changed")
    m=fixture_manifest();selected=pick(m["eligible"])
    args=(m,digest(m),digest(m["minute_sources"]),digest(selected),selected,fixture_provider)
    rows,secondary,calls=run_pilot(*args,dict(synthetic=True,pressure_verified=True,pressure_kind="QFE"))
    summaries={f:summary(rows,f,False) for f in FEATURES}
    expected=(-1,-1,1,-1)
    if calls!=12 or any(summaries[f]["n"]!=6 or summaries[f]["mean"]*d<=0 for f,d in zip(FEATURES,expected)):raise ValueError("synthetic feature integration expectations")
    # Metadata gating tested on same artificial local inputs without rerunning atmospheric features.
    denied=surface(fixture_provider(selected[0]["pair"],"event")["local"],dict(synthetic=True,pressure_verified=False))
    if "thetae_K_post30" in denied:raise ValueError("pressure metadata gate failed")
    out=dict(schema="wawp-phase5r4b2r4a-synthetic-integration-v1",status="synthetic_pass_real_extraction_disabled",synthetic=True,pilot_pairs=6,locked_pairs_accessed=0,provider_calls=calls,external_bytes=0,protocol_sha256=PROTOCOL_SHA,primary=summaries,coastal_domain_nodes=secondary[0]["gfs"]["q700_coastal_gkg"]["domain_nodes"],gfs_common_support_min={k:min(x["gfs"][k]["support"] for x in secondary) for k in secondary[0]["gfs"]},parallax_scenario_count=len(secondary[0]["parallax"]),metadata_gate_pass=True,notes=["Artificial fixtures, not real case values; no confirmatory statistics. Only two primary satellite offsets exercised; full 19-frame trajectory/real adapters remain R4b engineering.","Real manifest/source/pilot digests documented but not accepted by synthetic entrypoint. No private observations, archives or storage writes."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print(json.dumps(out,allow_nan=False),flush=True)
if __name__=="__main__":main()
