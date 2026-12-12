"""6B: one immutable collection, four concurrent retrospective analyses, no model export."""
from scripts.research_fixed_clock_prediction import *
from concurrent.futures import ThreadPoolExecutor
from threadpoolctl import threadpool_limits
import os,sys,hashlib
PROTOCOL=Path("audit/local_weather_signatures/PHASE6B_PROTOCOL.json")
EXPECTED={"schema":"wawp-phase6b-protocol-v1","status":"exploratory_candidate_manual_authorization_required","repository":"anzthebest0-cpu/wawp-forecast-engine","branch":"codex/local-weather-signature-research","archive_end_utc":"2026-11-23","train":"2025 Jan-Sep WITA","selection":"2025 Oct-Dec WITA","test":"2026 WITA reused","thresholds_mm":[0.1,0.5,1.5],"horizons_min":[15,30,60],"hourly_label":"direct_interval_ending_hour_same_source","parallel_workers":4,"minimum_public_n":100,"minimum_public_events":20,"minimum_public_event_days":15,"raw_archive_cap_bytes":130000000,"retention_days":7,"secret_name":"WAWP_RESEARCH_6B_CI_APPROVAL","environment":"wawp-research-6b","production_allowed":False,"locked_atmospheric_allowed":False,"default_real_execution":False}
def protocol():
    raw=PROTOCOL.read_bytes()
    if json.loads(raw)!=EXPECTED:raise ValueError("protocol drift")
    return hashlib.sha256(raw).hexdigest()
def gate(raw,sha,env,now):
    if any(env.get(k)!=v for k,v in {"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted"}.items()):raise ValueError("CI gate")
    x=json.loads(raw)
    required={"schema","protocol_sha256","approved_by","authorization_reference","expires_utc","temporary_ci_processing_approved","public_aggregate_release_approved","no_production_changes","no_locked_atmospheric_access"}
    if set(x)!=required or x["schema"]!="wawp-6b-ci-approval-v1" or x["protocol_sha256"]!=sha:raise ValueError("approval identity")
    if any(x[k] is not True for k in ("temporary_ci_processing_approved","public_aggregate_release_approved","no_production_changes","no_locked_atmospheric_access")):raise ValueError("approval scope")
    if any(not isinstance(x[k],str) or not x[k].strip() or len(x[k])>300 for k in ("approved_by","authorization_reference")):raise ValueError("approval reference")
    t=dt.datetime.fromisoformat(x["expires_utc"])
    if t.tzinfo is None or not now<t<=now+dt.timedelta(days=30):raise ValueError("approval expiry")
def collect_shared(drive,release,checkpoint):
    dm,rm=index(drive,DAY),index(release,DAY)
    months,recon,all_original=reconcile(drive,release)
    base=checkpoint_rain(checkpoint)
    hourly={t:(v,"checkpoint_legacy") for t,v in base.items() if t.strftime("%Y%m") not in all_original}
    for p in months.values():hourly.update({t:(v,"original_hourly") for t,v in original_hourly(p).items()})
    def read(day):
        k=day.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if not p or (k in dm and k in rm and sha(dm[k])!=sha(rm[k])):return {},None
        try:r,_,e,ok=read_day(p,day)
        except UnicodeError:return {},None
        u=e.split("|")[-1].split(",")
        return (r,e) if ok and len(u)==11 and u[7]=="hPa" and u[9]=="mm" and "|kt,deg,kt,deg," in e else ({},None)
    archive=[d for d in days() if d>=dt.date(2024,12,31)]
    prev,pe={},None;cur,ce=read(archive[0]);daily=[];issues=[];bins={};qc=co.Counter()
    for i,day in enumerate(archive):
        nxt,ne=read(archive[i+1]) if i+1<len(archive) else ({},None)
        start=dt.datetime.combine(day,dt.time())
        if ce is None:qc["unavailable_days"]+=1
        else:
            qc["accepted_days"]+=1
            def get(m,f):
                if m<0:return prev.get(m+1440,{}).get(f) if pe==ce else None
                if m>=1440:return nxt.get(m-1440,{}).get(f) if ne==ce else None
                return cur.get(m,{}).get(f)
            if start>=START and start+24*H<=SELECT:
                vals=[((m+480)%1440,get(m,"QNH")) for m in range(0,1440,60) if get(m,"QNH") is not None]
                b=fit_daily(vals)
                if b is not None:daily.append((day,ce,b))
            for end in range(60,1441,60):
                t=start+end*M
                v,src=hourly.get(t,(None,None));p,ps=hourly.get(t-H,(None,None))
                if v is None or p is None or src!=ps:continue
                _,inc=inspect([get(end+j,"RA") for j in range(-60,1)],v,p)
                if inc is None:continue
                qc["verified_hour_intervals"]+=1
                for j in range(4):
                    k=t-H+(j+1)*15*M
                    if k in bins:raise ValueError("duplicate candidate bin")
                    bins[k]=(sum(inc[j*15:(j+1)*15]),ce,src)
            for m in range(0,1440,15):
                t=start+m*M
                if split(t)=="outside":continue
                qc[split(t)+"_fixed_issues"]+=1
                f=features(get,m)
                if f is None:continue
                qc[split(t)+"_complete_features"]+=1
                issues.append((t,ce,f))
        prev,pe,cur,ce=cur,ce,nxt,ne
    return daily,issues,bins,qc,hourly

def direct_hourly(daily,issues,hourly):
    # Direct archived hourly amount, not requiring future minute counter reconstruction.
    refs=fit_reference(daily);rows=[]
    for t,era,(state,p,w,th) in issues:
        stage=split(t)
        if t.minute or split(t-64*M)!=stage or split(t+H)!=stage:continue
        v,src=hourly.get(t+H,(None,None));old,prev=hourly.get(t,(None,None))
        if v is None or old is None or src!=prev or ticks(v) is None:continue
        loc=t+WITA;minute=loc.hour*60
        ref=refs.get((era,loc.month)) or refs.get((era,0))
        if not ref:continue
        a=2*math.pi*minute/1440;b=2*math.pi*(loc.month-1)/12
        rows.append(dict(stage=stage,day=loc.date().isoformat(),minute=minute,month=loc.month,source=src,dry=state[-1]==0,rain_ticks=ticks(v),clock=[math.sin(a),math.cos(a),math.sin(2*a),math.cos(2*a),math.sin(b),math.cos(b)],state=state,pressure_raw=p,pressure_residual=[q-expected_change(ref[0],minute,j) for q,j in zip(p,(15,30,60))],wind=w,thermo=th))
    return rows
def labels(rr,q):return np.array([int(r["rain_ticks"]>=round(q*10)) for r in rr],int)
def eligible(rr,y):
    return len(rr)>=100 and int(y.sum())>=20 and int(len(y)-y.sum())>=20 and len({r["day"] for r,v in zip(rr,y) if v})>=15
def trainable(rr,y):
    return len(rr)>=100 and min(y.sum(),len(y)-y.sum())>=50 and len({r["day"] for r,v in zip(rr,y) if v})>=40
def X(rr,kind):
    if kind in ("no_rain","no_rain_pressure"):
        return np.array([r["clock"]+r["state"][:-2]+(r["pressure_raw"] if kind=="no_rain_pressure" else []) for r in rr],float)
    return design(rr,kind)
def fit_predict(tr,te,q,kinds):
    y=labels(tr,q)
    if not trainable(tr,y) or not te:return None
    out={}
    for k in kinds:
        if k=="climatology":out[k]=climatology(tr,y,te)
        elif k=="persistence":
            # Training-estimated probability conditional on causal preceding 60-min wet/dry state.
            groups={d:[int(sum(v for r,v in zip(tr,y) if r["dry"]==d)),sum(r["dry"]==d for r in tr)] for d in (True,False)}
            out[k]=np.array([(groups[r["dry"]][0]+.5)/(groups[r["dry"]][1]+1) for r in te])
        else:
            m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=SEED))
            m.fit(X(tr,k),y);out[k]=m.predict_proba(X(te,k))[:,1]
    return out
def partition(rr):return tuple([r for r in rr if r["stage"]==s] for s in ("train","selection","test"))
def group_metrics(rr,q,p,base,block=False):
    y=labels(rr,q)
    if not eligible(rr,y):return dict(status="insufficient_public_support")
    a=p[base];brier=float(np.mean((a-y)**2))
    if brier<=0:raise ValueError("baseline Brier")
    o={}
    for k,v in p.items():
        s=scores(y,v);s["relative_brier_gain_pct"]=100*(brier-s["brier"])/brier
        if block and k!=base:s["nominal_14d_brier_gain_ci"]=paired(y,a,v,[r["day"] for r in rr],14)
        o[k]=s
    return dict(status="exploratory",models=o,event_days=len({r["day"] for r,v in zip(rr,y) if v}))
def subset(rr,p,mask):
    return [r for r,m in zip(rr,mask) if m],{k:v[mask] for k,v in p.items()}
def seasonal(m):return ("DJF" if m in (12,1,2) else "MAM" if m<=5 else "JJA" if m<=8 else "SON")
def pressure_worker(data):
    out={}
    for h,rr in data.items():
        tr,se,te=partition(rr);z={}
        for q in THRESHOLDS:
            p=fit_predict(tr,te,q,("state","pressure_raw","pressure_residual"))
            if p is None:z[str(q)]={"status":"insufficient_training"};continue
            t={"overall":group_metrics(te,q,p,"state",q==.5)}
            if q==.5:
                for name in ("DJF","MAM","JJA","SON","checkpoint_legacy","original_hourly","dry","wet"):
                    mask=np.array([seasonal(r["month"])==name or r["source"]==name or (name=="dry" and r["dry"]) or (name=="wet" and not r["dry"]) for r in te])
                    a,b=subset(te,p,mask);t[name]=group_metrics(a,q,b,"state")
            z[str(q)]=t
        out[h]=z
    return out
def baseline_worker(data):
    out={}
    for h,rr in data.items():
        tr,se,te=partition(rr);p=fit_predict(tr,te,.5,("climatology","persistence","state","pressure_raw","no_rain","no_rain_pressure"))
        if p is None:out[h]={"status":"insufficient_training"};continue
        out[h]={"vs_state":group_metrics(te,.5,p,"state",True),"pressure_without_recent_rain":group_metrics(te,.5,{k:p[k] for k in ("no_rain","no_rain_pressure")},"no_rain",True)}
    return out
def exposure(r):
    # Entire 64-min lookback + 60-min forward window, WITA.
    t=dt.datetime.fromisoformat(r["day"])+r["minute"]*M
    a,z=t-64*M,t+60*M
    if z<dt.datetime(2025,10,1):return "pre_obstructed"
    if a>=dt.datetime(2025,11,1):return "post_improved_reported"
    return "transition"
def wind_worker(data):
    out={}
    for h,rr in data.items():
        tr,se,te=partition(rr)
        # Original train pre-relocation; selection post-Nov subset is not independent.
        result={}
        for name,train,test in (("pre_to_post",tr,[r for r in te if exposure(r)=="post_improved_reported"]),("pre_to_pre_selection",tr,[r for r in se if exposure(r)=="pre_obstructed"]),("post_only_train_to_test",[r for r in se if exposure(r)=="post_improved_reported"],[r for r in te if exposure(r)=="post_improved_reported"])):
            p=fit_predict(train,test,.5,("state","wind","pressure_raw"))
            result[name]=group_metrics(test,.5,p,"state",name=="pre_to_post") if p is not None else {"status":"insufficient_training_or_test"}
        out[h]=result
    return out
def reliability(y,p):
    edges=(0,.005,.01,.025,.05,.1,.2,.4,.7,1.000001)
    result=[]
    # Low-support bins suppressed, no exact issue times, no per-row predictions.
    for a,b in zip(edges,edges[1:]):
        m=(p>=a)&(p<b);n=int(m.sum())
        if n>=100 and int(y[m].sum())>=20 and int(n-y[m].sum())>=20:
            result.append(dict(lower=a,upper=min(b,1),n=n,forecast_mean=float(p[m].mean()),observed_rate=float(y[m].mean())))
    return result
def calibration_worker(data):
    out={}
    for h,rr in data.items():
        tr,se,te=partition(rr);kinds=("climatology","persistence","state","pressure_raw","pressure_residual","wind")
        p=fit_predict(tr,se+te,.5,kinds);y=labels(te,.5);sy=labels(se,.5)
        if p is None or not eligible(te,y) or not eligible(se,sy):out[h]={"status":"insufficient_support"};continue
        z={}
        for k,v in p.items():
            sp,tp=v[:len(se)],v[len(se):];cut=choose(sy,sp,[r["day"] for r in se])
            # Suppress contingency cells with fewer than 20 cases, but retain Brier/AP/AUC.
            sc=scores(y,tp,cut)
            if cut is not None and min(sc["hits"],sc["false_alarms"],sc["misses"])<20:sc=scores(y,tp)
            z[k]=dict(scores=sc,reliability_bins=reliability(y,tp),coverage_of_released_bins=sum(x["n"] for x in reliability(y,tp))/len(y))
        out[h]=z
    return out
WORKERS={"pressure":pressure_worker,"baselines":baseline_worker,"wind":wind_worker,"calibration":calibration_worker}
def parallel(data):
    # Single process shares read-only rows; BLAS capped to avoid oversubscription.
    with threadpool_limits(limits=1):
        with ThreadPoolExecutor(max_workers=4) as ex:
            tasks={k:ex.submit(fn,data) for k,fn in WORKERS.items()}
            return {k:f.result() for k,f in tasks.items()}
def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=("readiness","gate","execute"),required=True)
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path)
    a=p.parse_args()
    try:
        sha=protocol()
        if a.mode=="readiness":print(json.dumps(dict(schema="wawp-6b-readiness-v1",protocol_sha256=sha,workers=4,real_data_accessed=False)));return
        gate(os.environ.pop("WAWP_RESEARCH_6B_CI_APPROVAL",""),sha,os.environ,dt.datetime.now(dt.timezone.utc))
        if a.mode=="gate":print("Scoped authorization attestation validated.");return
        daily,issues,bins,qc,hourly=collect_shared(a.drive,a.release,a.checkpoint)
        if qc["accepted_days"]<600:raise ValueError("insufficient archive support")
        data={str(h):assemble(daily,issues,bins,h)[0] for h in HORIZONS}
        data["direct_hourly_60"]=direct_hourly(daily,issues,hourly)
        result=parallel(data)
        report=dict(schema="wawp-phase6b-exploratory-v1",status="retrospective_no_promotion",protocol_sha256=sha,workers=4,archive_collections=1,accepted_days=qc["accepted_days"],results=result,new_atmospheric_bytes=0,locked_atmospheric_pairs_accessed=0,notes=["2026 previously inspected; no independent skill or causal inference. Same common feature cohort; direct hourly label not independent gauge. No-rain models still condition on complete past rain availability. Wind post-only training gate may be underpowered; no forced fit. Nominal intervals exploratory. No models or raw data exported."])
        a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print("Four exploratory reviews completed; restricted aggregates prepared.")
    except Exception:
        print("6B blocked or failed; private details withheld.",file=sys.stderr);raise SystemExit(1) from None
if __name__=="__main__":main()
