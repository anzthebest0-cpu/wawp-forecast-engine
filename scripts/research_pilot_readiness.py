"""P4: candidate exploratory amendment, local-only six-pair runner, default denied.
No GitHub Action real execution, private row export or durable pair storage.
"""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,json,math,os,stat,sys
from pathlib import Path
import numpy as np
from scripts.research_integrated_features import ARP,PROTOCOL_SHA,REAL_ELIGIBLE,REAL_SOURCES,REAL_PILOT,_coastal_calculations
from scripts.research_cohort_governance import verify_real_manifest,verify_requested,verify_minute_sources,metadata_readiness
from scripts.research_multiscale_minute_qc import frozen,reader,required_days,anchors,case
from scripts.research_multiscale_manifest import digest
from scripts.research_historical_extraction import build_plan,local_features,OFFSETS,PRE,Budget,M,SAT_DISK_FIELDS
from scripts.research_multiscale_inference import FEATURES
import scripts.research_native_retrieval as native
AMENDMENT={"schema":"wawp-phase5r4b2r4b-p4-exploratory-amendment-v1","status":"candidate_pending_local_authorization","base_protocol_sha256":"c3db68cf8be5850104e3adadf3864a5ddf1a27ef5237eb1289eb13959984cad6","eligible_sha256":"1f7d1ed868e301cb74ef78a06a09f9dd224e080db8229ebcc8c192a269c14d22","sources_sha256":"99f07ae10633e1113461559f2c04022c56f829af1569ea09ff2c09a5f72b682e","pilot_sha256":"36ec8c92cd90b2d3bfbaceeb1fbdc37b9e9727c587682eee700ada34fb57555b","pilot_pairs":6,"locked_pairs":18,"station_basis":"provisional_official_ARP_not_surveyed_AWOS","arp":[-4.344988888888889,121.522175],"enabled_exploratory":["H1","H2","H3"],"withheld":["H4"],"wind_regime":"WITA_before_Oct2025_obstructed_Oct2025_uncertain_from_Nov2025_improved_reported","secondary":"descriptive_only_no_wind_pooling_no_imputation","timing":"nominal_plus_30min_assumption_not_receipt","rain_label":"hourly_anchor_internal_consistency_not_independent_verification","transfer_cap_bytes":1300000000,"storage_mode":"local_aggregate_only_no_pair_persistence","minimum_aggregate_n":5,"authorization":{"real_pilot":False,"locked":False,"production":False,"private_pair_storage":False,"local_approval_required":True}}
APPROVAL_KEYS={"schema","amendment_sha256","pilot_sha256","approved_by","authorization_reference","expires_utc","local_aggregate_only","public_archive_requests_approved","no_locked_access","no_production_changes"}
def checked_amendment(protocol,path):
    if hashlib.sha256(protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("base protocol drift")
    raw=path.read_bytes()
    if json.loads(raw)!=AMENDMENT:raise ValueError("candidate amendment drift")
    return hashlib.sha256(raw).hexdigest()
def owner_dir(path):
    path=Path(path);s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700 or path.resolve()!=path.absolute():raise ValueError("private directory contract")
    return path
def private_read(path,cap=4_000_000):
    path=Path(path);owner_dir(path.parent)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_size>cap:raise ValueError("private input contract")
        return json.load(f)
def check_approval(a,sha,now):
    if not isinstance(a,dict) or set(a)!=APPROVAL_KEYS or a["schema"]!="wawp-p4-local-pilot-approval-v1" or a["amendment_sha256"]!=sha or a["pilot_sha256"]!=REAL_PILOT:raise ValueError("approval identity")
    for k in ("local_aggregate_only","public_archive_requests_approved","no_locked_access","no_production_changes"):
        if a[k] is not True:raise ValueError("approval scope")
    for k in ("approved_by","authorization_reference"):
        if not isinstance(a[k],str) or not a[k].strip() or len(a[k])>300:raise ValueError("approval provenance")
    expiry=dt.datetime.fromisoformat(a["expires_utc"])
    if expiry.tzinfo is None or not now<expiry<=now+dt.timedelta(days=30):raise ValueError("approval validity window")
    # This validates a local recorded attestation, NOT the institutional authority of its author.
    return True
def assert_local():
    if os.name!="posix" or any(os.environ.get(k) for k in ("CI","GITHUB_ACTIONS","RUNNER_TEMP")):raise ValueError("real runner prohibited in CI")
def primary_and_secondary(a,b):
    # Native HSD decoder already validates identity, geometry, radiance and disk coverage.
    def value(o,h,r,k):
        x,y=a.get(o),b.get(o)
        if x is None or y is None:return None
        return x[str(h)][str(r)][k]-y[str(h)][str(r)][k]
    primary={FEATURES[0]:value(-30,0,50,"p10_K"),FEATURES[1]:None}
    x,y=value(-30,0,50,"p10_K"),value(-90,0,50,"p10_K")
    if x is not None and y is not None:primary[FEATURES[1]]=x-y
    secondary={}
    for o in OFFSETS:
        for h in native.HEIGHTS:
            for r in native.RADII:
                for k in SAT_DISK_FIELDS:
                    secondary[f"sat|{o}|{h}|{r}|{k}"]=value(o,h,r,k)
            for k in ("nearest_235","nearest_210"):
                x,y=a.get(o),b.get(o)
                if x is None or y is None:continue
                u,v=x[str(h)][k],y[str(h)][k]
                secondary[f"proximity|{o}|{h}|{k}|both_uncensored"]=int(not u["right_censored"] and not v["right_censored"])
                secondary[f"proximity|{o}|{h}|{k}|delta_km"]=u["distance_km"]-v["distance_km"] if not u["right_censored"] and not v["right_censored"] else None
    return primary,secondary
def summarize(values):
    v=[x for x in values if x is not None and math.isfinite(x)]
    n=len(v)
    # Suppress small-cell numerical summaries; no min/max, LOEO, IDs or month bins.
    return dict(n=n,mean=float(np.mean(v)) if n>=5 else None,median=float(np.median(v)) if n>=5 else None,iqr=np.quantile(v,[.25,.75]).tolist() if n>=5 else None)
def selected_inputs(private,eligible_path):
    # Rebuild original frozen hourly manifest read-only and QC exact selected sources.
    hourly,original=frozen(private/"drive",private/"release",private/"checkpoint.db.zst")
    manifest=private_read(eligible_path)
    chosen=verify_real_manifest(manifest,original)
    verify_requested(chosen,chosen)
    days,_,sources=reader(private/"drive",private/"release",required_days([x["pair"] for x in chosen]))
    verify_minute_sources(chosen,manifest["minute_sources"],sources)
    for x in chosen:
        t,c=anchors(x["pair"]);src=x["pair"]["provenance"]
        e=case(t,"event",src,hourly,days);d=case(c,"control",src,hourly,days)
        if e["errors"] or d["errors"] or e["era"]!=d["era"] or digest(e["era"])!=x["minute_header_sha256"] or e["onset"]!=x["candidate_onset_offset_min"]:raise ValueError("selected minute QC drift")
    return build_plan(chosen),days
class Transport:
    def __init__(self,plans,refs,budget):
        if len(plans)!=6:raise ValueError("six-pair plan only")
        self.anchors={m["anchor"] for p in plans for m in (p["event"],p["control"])}
        if len(self.anchors)!=12:raise ValueError("12 member plan only")
        self.refs=refs;self.budget=budget;self.cache={};self.fail=co.Counter();self.support=co.Counter()
    def guard(self,t):
        if t not in self.anchors:raise ValueError("unselected anchor")
    def gfs(self,t):
        self.guard(t)
        c,lead=native.cycle(t);date=c.strftime("%Y%m%d");clock=c.strftime("%H")
        stem=f"{native.GFS}/gfs.{date}/{clock}/atmos/gfs.t{clock}z.pgrb2.0p25.f{lead:03d}"
        rows=native.parse_index(native.fetch(self.budget,stem+".idx",200_000)[0]);plan=native.ranges(rows)
        if sum(z-a+2 for a,z in plan.values())>self.budget.cap-self.budget.reserved:raise ValueError("GFS budget")
        fields={}
        for key,(a,z) in plan.items():
            size=z-a+1;data,h,status=native.fetch(self.budget,stem,size,f"bytes={a}-{z}")
            cr={k.lower():v for k,v in h.items()}.get("content-range","")
            if status!=206 or not cr.startswith(f"bytes {a}-{z}/") or len(data)!=size or data[:4]!=b"GRIB" or data[-4:]!=b"7777" or int.from_bytes(data[8:16],"big")!=size:raise ValueError("GRIB response")
            yy,xx,v,_=native.decode_grib(data,key,c,t);fields[key]=v
        self.support["gfs_members"]+=1
        return dict(lat=yy,lon=xx,lead_h=lead,fields=fields,units={k:x[3] for k,x in native.FIELDS.items()})
    def satellite(self,t):
        self.guard(t);frames={}
        for off in OFFSETS:
            nominal=t+off*M
            try:
                base,key,size,platform=native.listing(nominal,self.budget)
                data,_,_=native.fetch(self.budget,base+"/"+native.p.quote(key,safe="/"),size)
                if len(data)!=size:raise ValueError("segment length")
                f=native.decode_hsd(data,key,platform,nominal,ARP,self.refs[platform],self.cache,False)
                a=dt.datetime.fromisoformat(f["hsd_timing"]["header_start_utc"]);z=dt.datetime.fromisoformat(f["hsd_timing"]["header_end_utc"])
                if not nominal-2*M<=a<=z<=nominal+12*M or (off in PRE and z>t) or f["cropped_inversion_warnings"]:raise ValueError("frame quality")
                frames[off]={h:v["diagnostics"] for h,v in f["height_scenarios"].items()}
                self.support["satellite_frames"]+=1;self.support["potential_pre_anchor_frames"]+=int(off in PRE)
                self.support["native_log_warnings"]+=f["native_log_warnings"]
            except Exception:
                self.fail["satellite_unavailable"]+=1
                # No dates, URLs, exception strings or case progress in logs.
                if self.budget.cap-self.budget.reserved<200001:break
        return frames
def aggregate_run(plans,days,transport):
    primary=co.defaultdict(list);secondary=co.defaultdict(list);wind=co.defaultdict(list);complete=0
    for p in plans:
        a,b=p["event"],p["control"];members=[]
        for m in (a,b):
            t=m["anchor"];g=None
            try:g=transport.gfs(t)
            except Exception:transport.fail["gfs_unavailable"]+=1
            frames=transport.satellite(t)
            members.append((g,frames,local_features(t,days)))
        (eg,es,el),(cg,cs,cl)=members
        q,s=primary_and_secondary(es,cs);q[FEATURES[2]]=None;q[FEATURES[3]]=None
        if eg is not None and cg is not None:
            try:
                g=_coastal_calculations(eg,cg,ARP)
                for k,v in g.items():
                    d=v["event"]-v["control"] if v["reason"] is None else None
                    s["gfs|"+k]=d
                    if k==FEATURES[2]:q[k]=d
            except Exception:transport.fail["gfs_feature_unavailable"]+=1
        for k in FEATURES:primary[k].append(q[k])
        for k,v in s.items():secondary[k].append(v)
        for k in el:
            x,y=el[k],cl[k];v=x-y if x is not None and y is not None else None
            if k.startswith(("WS_","wind_vector_")):
                if p["regime"] in ("pre_obstructed","post_improved_reported"):wind[p["regime"]+"|"+k].append(v)
            else:secondary["local|"+k].append(v)
        complete+=int(eg is not None and cg is not None and len(es)==len(cs)==19 and all(q[k] is not None for k in FEATURES[:3]))
    return dict(schema="wawp-p4-local-exploratory-aggregate-v1",status="exploratory_complete" if complete>=5 else "incomplete_exploratory",pairs=6,complete_pairs=complete,primary={k:summarize(v) for k,v in primary.items()},H4_reason="metadata_unverified",secondary={k:summarize(v) for k,v in secondary.items() if sum(x is not None for x in v)>=5},wind_regime_summaries={k:summarize(v) for k,v in wind.items() if sum(x is not None for x in v)>=5},support=dict(transport.support),failure_counts=dict(transport.fail),received_bytes=transport.budget.received,reserved_bytes=transport.budget.reserved,locked_pairs_accessed=0,notes=["Private local aggregate only. No pair rows, dates, identities, p-values or forecast skill. H4 withheld. No small-cell estimates, no imputation, no pooled wind estimates."])
def write_aggregate(path,value):
    path=Path(path);owner_dir(path.parent)
    data=json.dumps(value,allow_nan=False,sort_keys=True,indent=2).encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
def readiness(protocol,amendment,metadata):
    sha=checked_amendment(protocol,amendment)
    return dict(schema="wawp-p4-readiness-v1",status="candidate_prepared_real_disabled",amendment_sha256=sha,base_protocol_sha256=PROTOCOL_SHA,real_runner_implemented=True,real_manifest_verified=False,actual_storage_authorized=False,real_pilot_executed=False,locked_pairs_accessed=0,external_bytes=0,station_metadata=metadata_readiness(json.loads(metadata.read_text())),pending=["institutional local aggregate-only authorization","private manifest reconstruction and exact source revalidation","validated public reference NPZ copies from B0a","local execution review"],durable_pair_storage="not approved and not implemented in real runner")
def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=("readiness","local-pilot"),required=True)
    for k in ("protocol","amendment","out"):p.add_argument("--"+k,type=Path,required=True)
    for k in ("metadata","approval","private","eligible","reference"):p.add_argument("--"+k,type=Path)
    a=p.parse_args()
    if a.mode=="readiness":
        v=readiness(a.protocol,a.amendment,a.metadata);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(v,indent=2)+"\n");print(json.dumps(v),flush=True);return
    try:
        assert_local();sha=checked_amendment(a.protocol,a.amendment)
        check_approval(private_read(a.approval),sha,dt.datetime.now(dt.timezone.utc))
        private=owner_dir(a.private);owner_dir(a.out.parent)
        if a.out.exists() or a.out.is_symlink():raise ValueError("output already exists")
        if a.eligible.parent.resolve()!=private.resolve():raise ValueError("eligible location")
        # Public references must be independently recovered from the existing validated artifact.
        refs={"Himawari-8":a.reference/"20251015_himawari.npz","Himawari-9":a.reference/"20260415_himawari.npz"}
        for f in refs.values():
            with np.load(f,allow_pickle=False) as z:
                if any(z[k].shape!=(326,258) for k in ("latitude","longitude","brightness_temperature_k")) or np.isfinite(z["brightness_temperature_k"]).sum()!=82490:raise ValueError("reference shape")
        plans,days=selected_inputs(private,a.eligible)
        transport=Transport(plans,refs,Budget(AMENDMENT["transfer_cap_bytes"]))
        v=aggregate_run(plans,days,transport);write_aggregate(a.out,v)
        print("Local aggregate saved; review privately.",flush=True)
        if v["status"]!="exploratory_complete":raise SystemExit(1)
    except Exception:
        print("Local pilot blocked or failed; inspect inputs and authorization privately. No case details logged.",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
