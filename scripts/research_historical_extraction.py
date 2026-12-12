"""R4b-P2b: offline historical extraction contracts; synthetic execution only."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,json,math
from pathlib import Path
import numpy as np
from scripts.research_cohort_governance import fixture,_verify,verify_requested,verify_minute_sources,verify_real_manifest
from scripts.research_integrated_features import ARP,PROTOCOL_SHA,FEATURES,fixture_provider,coastal_features
from scripts.research_multiscale_manifest import digest
from scripts.research_multiscale_minute_qc import anchors
from scripts.research_local_mechanisms import mean_vector
from scripts.research_satellite_method import HEIGHTS,RADII,geometry,metrics
from scripts.research_multiscale_inference import opaque,summary
M=dt.timedelta(minutes=1);H=60*M;WITA=8*H
OFFSETS=tuple(range(-120,61,10))
PRE=tuple(o for o in OFFSETS if o+30<=0)
PRE_START=dt.datetime(2025,10,1);POST_START=dt.datetime(2025,11,1)
REGIMES=("pre_obstructed","transition_uncertain","post_improved_reported")
BUDGET=1_300_000_000
def regime(t):
    if t.tzinfo is not None:raise ValueError("expected naive UTC station clock")
    local=t+WITA
    return REGIMES[0] if local<PRE_START else REGIMES[1] if local<POST_START else REGIMES[2]
def window_regime(t):
    # Every minute used by local analysis, including trailing 5-min wind and future diagnostic.
    a,z=regime(t-184*M),regime(t+120*M)
    return a if a==z else "transition_uncertain"
def pair_regime(e,c):
    a,b=window_regime(e),window_regime(c)
    return a if a==b else "mixed_or_transition"
def cycle(t):
    if t.tzinfo is not None or t.minute or t.second or t.microsecond:raise ValueError("hourly UTC anchor required")
    q=t-6*H;c=q.replace(hour=q.hour//6*6)
    lead=int((t-c)/H)
    if lead not in range(6,12):raise ValueError("GFS lead")
    return c,lead
def member_plan(t):
    c,lead=cycle(t)
    return dict(anchor=t,gfs_cycle=c,gfs_lead=lead,regime=window_regime(t),satellite={o:t+o*M for o in OFFSETS})
def build_plan(selected):
    if len(selected)!=6 or len({digest(x["pair"]) for x in selected})!=6:raise ValueError("pilot membership")
    out=[]
    for x in selected:
        e,c=anchors(x["pair"]);a,b=member_plan(e),member_plan(c)
        if e==c or a["gfs_lead"]!=b["gfs_lead"]:raise ValueError("paired clock mismatch")
        out.append(dict(pair=x["pair"],event=a,control=b,regime=pair_regime(e,c)))
    if len({m["anchor"] for x in out for m in (x["event"],x["control"])})!=12:raise ValueError("duplicate anchors")
    return out
def authorized_real_plan(manifest,original,actual_sources,requested):
    """Offline contract only. Not authorization for retrieval; no real runner exists."""
    selected=verify_real_manifest(manifest,original)
    verify_requested(selected,requested)
    verify_minute_sources(selected,manifest["minute_sources"],actual_sources)
    return build_plan(selected)
class Budget:
    """Reserve maximum bytes before an attempted response; no retry credits on failures."""
    def __init__(self,cap=BUDGET):
        if not isinstance(cap,int) or not 0<cap<=BUDGET:raise ValueError("budget cap")
        self.cap=cap;self.reserved=0;self.received=0;self.calls=0
    def reserve(self,maximum):
        if not isinstance(maximum,int) or maximum<=0 or self.reserved+maximum>self.cap:raise ValueError("transfer cap")
        self.reserved+=maximum;self.calls+=1
    def receive(self,maximum,actual):
        if not 0<=actual<=maximum or self.received+actual>self.reserved:raise ValueError("transfer accounting")
        self.received+=actual
def local_features(t,days):
    """Read existing in-memory QC rows only. No station pressure guessed from QNH."""
    def get(m,f):
        x=t+m*M;rr,_,why=days.get(x.date(),({},None,"missing"))
        return None if why else rr.get(x.hour*60+x.minute,{}).get(f)
    out={}
    for tag,a,b in (("pre30",-30,0),("post10",0,10),("post30",0,30)):
        for f in ("T","Td","RH","QNH","WS"):
            x,y=get(a,f),get(b,f)
            out[f+"_"+tag]=y-x if x is not None and y is not None else None
        # VPD in hPa from temperature and dew point only; no pressure metadata needed.
        def vpd(m):
            x,y=get(m,"T"),get(m,"Td")
            if x is None or y is None or not -50<=y<=x<=65:return None
            es=lambda q:6.112*math.exp(17.67*q/(q+243.5))
            return es(x)-es(y)
        x,y=vpd(a),vpd(b)
        out["vpd_hPa_"+tag]=y-x if x is not None and y is not None else None
        u,v=mean_vector(get,a,5),mean_vector(get,b,5)
        out["wind_vector_change_kt_"+tag]=math.hypot(v[0]-u[0],v[1]-u[1]) if u is not None and v is not None else None
    return out
LOCAL_FIELDS=tuple(f+"_"+tag for tag in ("pre30","post10","post30") for f in ("T","Td","RH","QNH","WS","vpd_hPa","wind_vector_change_kt"))
SAT_DISK_FIELDS=("p10_K","p25_K","mean_K","min_K","cold_fraction_235K","cold_fraction_210K","cold_fraction_255K")
def frame_metrics(f,off):
    """Validated-style synthetic metrics input; real adapter deliberately not enabled."""
    if f is None:return None,"missing_frame"
    if f.get("synthetic") is not True:raise ValueError("real frame disabled")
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
def satellite_features(e,c):
    if set(e)-set(OFFSETS) or set(c)-set(OFFSETS):raise ValueError("unexpected satellite offset")
    v={};trajectory={};fail=co.Counter()
    for off in OFFSETS:
        a,ar=frame_metrics(e.get(off),off);b,br=frame_metrics(c.get(off),off)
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
def artificial_frames(role):
    # Use real R2 geometry and metrics on synthetic BT; linear shifts make exact known deltas.
    # Reuse geometric weights, no repeated coordinate computations for 19 artificial offsets.
    f=fixture_provider({},role)["sat"][-90];la,lo,w=f["lat"],f["lon"],f["area"]
    d={h:geometry(la,lo,140.7,ARP,h)[0] for h in HEIGHTS}
    result={}
    for off in OFFSETS:
        bt=f["bt"]-(off+90)/60*(2 if role=="event" else 0)
        result[off]=dict(synthetic=True,nominal_offset=off,scan_start_offset=off+5.1,scan_end_offset=off+6.1,height_scenarios={str(h):metrics(bt,w,d[h]) for h in HEIGHTS})
    return result
def artificial_local(t,role):
    rows=co.defaultdict(dict)
    for m in range(-184,121):
        x=t+m*M;a=max(0,m)/30 if role=="event" else 0
        rows[x.date()][x.hour*60+x.minute]=dict(T=29-.3*a,Td=24-.1*a,RH=75+a,QNH=1010+.2*a,WS=3+a,WD=90)
    return {d:(rr,"synthetic",None) for d,rr in rows.items()}
def execute_synthetic(manifest,requested):
    # Reconstruct fixture independently; no external provider or real-data mode.
    expected,selected=fixture()
    if manifest!=expected:raise ValueError("only artificial fixture permitted")
    p=digest(selected)
    verified=_verify(manifest,digest(expected),digest(expected["minute_sources"]),p,expected["original_manifest_sha256"])
    verify_requested(verified,requested,p)
    verify_minute_sources(verified,manifest["minute_sources"],manifest["minute_sources"])
    plans=build_plan(verified);rows=[];regimes=co.Counter();missing=co.Counter();support=co.Counter();wind_by=co.defaultdict(list)
    # Identical artificial atmospheric fields per role; safe to cache in memory.
    frames={r:artificial_frames(r) for r in ("event","control")}
    models={r:fixture_provider({},r)["gfs"] for r in ("event","control")}
    for x in plans:
        pair=x["pair"];regimes[x["regime"]]+=1
        a,b=x["event"],x["control"]
        g=coastal_features(dict(models["event"],lead_h=a["gfs_lead"]),dict(models["control"],lead_h=b["gfs_lead"]),ARP)
        h1,h2,traj,fail=satellite_features(frames["event"],frames["control"]);missing.update(fail)
        for off,v in traj.items():
            support["paired_frames"]+=int(v["reason"] is None)
            support["predictor_eligible_paired_frames"]+=int(v["predictor_eligible"])
        local=[local_features(m["anchor"],artificial_local(m["anchor"],role)) for m,role in ((a,"event"),(b,"control"))]
        if any(set(z)!=set(LOCAL_FIELDS) for z in local):raise ValueError("local secondary schema")
        for k in ("wind_vector_change_kt_pre30","wind_vector_change_kt_post30"):
            v=record(local[0][k],local[1][k])
            if v["reason"] is None:wind_by[(x["regime"],k)].append(v["event"]-v["control"])
        h3={k:g["q700_coastal_gkg"][k] for k in ("event","control","reason")}
        h4=record(None,None,"metadata_unverified")
        key=b"artificial-only R4b-P2b hmac secret"
        rows.append(dict(pair_id=opaque(key,"pair",digest(pair)),month_id=opaque(key,"month",str(pair["year"])+"|"+str(pair["month"])),cohort="pilot_6",year=pair["year"],provenance=pair["provenance"],synthetic=True,features=dict(zip(FEATURES,(h1,h2,h3,h4)))))
    return dict(synthetic_pilot_pairs=len(rows),planned_gfs_members=12,planned_satellite_member_frames=12*len(OFFSETS),planned_pre_anchor_member_frames=12*len(PRE),paired_frame_support=dict(support),missing_frame_pair_reasons=dict(missing),synthetic_regime_counts=dict(regimes),synthetic_wind_by_regime={r+"|"+k:dict(n=len(v),mean=float(np.mean(v))) for (r,k),v in wind_by.items()},primary={f:summary(rows,f,False) for f in FEATURES},pressure_metadata_gate="H4 withheld",real_pilot_allowed=False,real_locked_allowed=False,real_storage_approved=False,external_bytes=0)
def main():
    p=argparse.ArgumentParser()
    for k in ("protocol","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    if hashlib.sha256(a.protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("protocol drift")
    m,selected=fixture();x=execute_synthetic(m,selected)
    if x["paired_frame_support"]!={"paired_frames":114,"predictor_eligible_paired_frames":60}:raise ValueError("trajectory support")
    if any(x["primary"][f]["n"]!=6 for f in FEATURES[:3]) or x["primary"][FEATURES[3]]["n"]!=0:raise ValueError("primary feature gate")
    report=dict(schema="wawp-phase5r4b2r4b-p2b-extraction-contract-v1",status="synthetic_trajectory_pass_real_disabled",protocol_sha256=PROTOCOL_SHA,**x,notes=["Personnel recollection: previous wind obstacle, approximately NE but uncertain; pre/transition/post flags on complete local windows. No wind correction or production changes.","No real input CLI, network transport, private feature persistence or locked access. Offline real plan verifier not executed. Native real generalized GFS/HSD payload retrieval bridge remains pending.","All 19 offsets evaluated; nominal end+20 min is hypothetical latency, not historical receipt evidence. Only -120..-30 potentially available. Post-anchor diagnostics not predictors.","Synthetic fixtures only; wind strata illustrative, no scientific inference. H4 withheld; candidate protocol unchanged."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n");print(json.dumps(report,allow_nan=False),flush=True)
if __name__=="__main__":main()
