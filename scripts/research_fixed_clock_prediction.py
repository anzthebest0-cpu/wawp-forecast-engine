"""5R3D: fixed-clock future rainfall prediction, strict same-header experiment.
No operational writes or raw observation exports.
"""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import average_precision_score,roc_auc_score
from scripts.audit_full_minute_archive import DAY,days,index,read_day,sha,checkpoint_rain,original_hourly
from scripts.reconcile_hourly_originals import reconcile
from scripts.audit_minute_rain_reconstruction import inspect,ticks
from scripts.research_pressure_tides import fit_daily,fit_reference,expected_change
from scripts.research_local_mechanisms import mean_vector
H=dt.timedelta(hours=1);M=dt.timedelta(minutes=1);WITA=8*H
START=dt.datetime(2025,1,1)-WITA
SELECT=dt.datetime(2025,10,1)-WITA
TEST=dt.datetime(2026,1,1)-WITA
HORIZONS=(15,30,60)
KINDS=("state","pressure_raw","pressure_residual","wind","thermo","combined")
SEED=20261211
THRESHOLDS=(.1,.5,1.5)
PROB_THRESHOLDS=(.005,.01,.02,.03,.05,.075,.1,.15,.2,.3,.4,.5,.65,.8)

def split(t):
    return "outside" if t<START else "train" if t<SELECT else "selection" if t<TEST else "test"

def causal_rain(get,m,n):
    """Past-only candidate increments; never validate against a later hour."""
    a=[ticks(get(i,"RA")) for i in range(m-n,m+1)]
    if any(v is None for v in a):return None
    inc=[y if (m-n+j)%60==1 else y-x for j,(x,y) in enumerate(zip(a,a[1:]),1)]
    if any(v<0 for v in inc):return None
    return sum(inc)

def features(get,m):
    state=[get(m,f) for f in ("T","Td","RH","QNH","WS")]
    uv=mean_vector(get,m,5)
    rain=[causal_rain(get,m,w) for w in (15,60)]
    if any(v is None for v in state+rain) or uv is None:return None
    state.extend([*uv,*[v/10 for v in rain]])
    pressure=[];wind=[];thermo=[]
    for w in (15,30,60):
        old=[get(m-w,f) for f in ("T","Td","RH","QNH","WS")]
        u0=mean_vector(get,m-w,5)
        if any(v is None for v in old) or u0 is None:return None
        pressure.append(state[3]-old[3])
        du,dv=uv[0]-u0[0],uv[1]-u0[1]
        wind.extend([du,dv,math.hypot(du,dv),state[4]-old[4]])
        thermo.extend(state[j]-old[j] for j in (0,1,2))
    return state,pressure,wind,thermo

def collect(drive,release,checkpoint):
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
    return daily,issues,bins,qc,recon,sorted(all_original-set(months))

def assemble(daily,issues,bins,horizon):
    refs=fit_reference(daily);rows=[];qc=co.Counter()
    for t,era,(state,pressure,wind,thermo) in issues:
        stage=split(t)
        # Purge year/selection boundary for feature lookback and target horizon.
        if split(t-64*M)!=stage or split(t+horizon*M)!=stage:continue
        local=t+WITA
        r=refs.get((era,local.month)) or refs.get((era,0))
        if not r:qc[stage+"_reference_unavailable"]+=1;continue
        minute=local.hour*60+local.minute
        residual=[p-expected_change(r[0],minute,w) for p,w in zip(pressure,(15,30,60))]
        future=[bins.get(t+j*M) for j in range(15,horizon+1,15)]
        if any(v is None for v in future):qc[stage+"_future_label_missing"]+=1;continue
        if any(v[1]!=era for v in future) or len({v[2] for v in future})!=1:
            qc[stage+"_future_provenance_change"]+=1;continue
        ticks_total=sum(v[0] for v in future)
        a=2*math.pi*minute/1440;b=2*math.pi*(local.month-1)/12
        rows.append({"stage":stage,"day":local.date().isoformat(),"minute":minute,"month":local.month,
                     "source":future[0][2],"dry":state[-1]==0,"rain_ticks":ticks_total,
                     "clock":[math.sin(a),math.cos(a),math.sin(2*a),math.cos(2*a),math.sin(b),math.cos(b)],
                     "state":state,"pressure_raw":pressure,"pressure_residual":residual,"wind":wind,"thermo":thermo})
    return rows,dict(qc)

def design(rows,kind):
    x=[]
    for r in rows:
        a=r["clock"]+r["state"]
        if kind=="combined":a+=r["pressure_residual"]+r["wind"]+r["thermo"]
        elif kind!="state":a+=r[kind]
        x.append(a)
    return np.asarray(x,dtype=float)

def climatology(train,y,rows):
    p=(y.sum()+.5)/(len(y)+1);bins=co.defaultdict(lambda:[0,0])
    for r,v in zip(train,y):
        a=bins[(r["month"],r["minute"])];a[0]+=int(v);a[1]+=1
    return np.array([(bins[(r["month"],r["minute"])][0]+20*p)/(bins[(r["month"],r["minute"])][1]+20) for r in rows])

def scores(y,p,threshold=None):
    n=len(y);events=int(y.sum())
    if not n:return {"n":0,"events":0}
    out={"n":n,"events":events,"prevalence":events/n,"brier":float(np.mean((p-y)**2)),
         "ap":float(average_precision_score(y,p)) if 0<events<n else None,
         "auc":float(roc_auc_score(y,p)) if 0<events<n else None,"mean_probability":float(p.mean()),"threshold":threshold}
    if threshold is not None:
        yes=p>=threshold;hit=int(np.sum(yes&(y==1)));fa=int(np.sum(yes&(y==0)));miss=events-hit
        out.update(hits=hit,false_alarms=fa,misses=miss,pod=hit/events if events else None,
                   far=fa/(hit+fa) if hit+fa else None,csi=hit/(hit+fa+miss) if hit+fa+miss else None)
    return out

def choose(y,p,dates):
    if y.sum()<20 or len({d for d,v in zip(dates,y) if v})<15:return None
    return max(PROB_THRESHOLDS,key=lambda t:(scores(y,p,t)["csi"] or 0,t))

def support(rows,y):
    return {"n":len(rows),"events":int(y.sum()),"event_days":len({r["day"] for r,v in zip(rows,y) if v}),
            "days":len({r["day"] for r in rows}),"sources":dict(co.Counter(r["source"] for r in rows)),
            "dry_antecedent_n":sum(r["dry"] for r in rows)}

def paired(y,a,b,dates,width,full=False):
    if len({d for d,v in zip(dates,y) if v})<20:return None
    groups=co.defaultdict(list)
    for i,d in enumerate(dates):groups[dt.date.fromisoformat(d).toordinal()//width].append(i)
    blocks=[np.array(v) for v in groups.values()]
    pos=sum(bool(y[ix].sum()) for ix in blocks)
    if pos<8:return None
    rng=np.random.default_rng(SEED+width);vals=[]
    for _ in range(300):
        ix=np.concatenate([blocks[j] for j in rng.integers(0,len(blocks),len(blocks))])
        yy=y[ix];aa=a[ix];bb=b[ix]
        if not 0<yy.sum()<len(yy):continue
        v=[float(np.mean((aa-yy)**2-(bb-yy)**2))]
        if full:v.extend([average_precision_score(yy,bb)-average_precision_score(yy,aa),roc_auc_score(yy,bb)-roc_auc_score(yy,aa)])
        vals.append(v)
    if len(vals)<240:return None
    q=np.quantile(vals,[.025,.975],axis=0)
    return {"blocks":len(blocks),"event_blocks":pos,"replicates":len(vals),
            **{k:[float(x) for x in q[:,j]] for j,k in enumerate(("brier_gain","ap_gain","auc_gain") if full else ("brier_gain",))}}

def experiment(rows,threshold):
    tr,se,te=([r for r in rows if r["stage"]==stage] for stage in ("train","selection","test"))
    y,sy,ty=(np.array([int(r["rain_ticks"]>=round(threshold*10)) for r in rr],dtype=int) for rr in (tr,se,te))
    sup={k:support(rr,yy) for k,rr,yy in (("train",tr,y),("selection",se,sy),("test",te,ty))}
    out={"support":sup,"status":"insufficient_support"}
    if len(tr)<100 or min(y.sum(),len(y)-y.sum())<50 or sup["train"]["event_days"]<40 or not len(se) or not len(te) or not 0<ty.sum()<len(ty):return out
    models={}
    for k in KINDS:
        m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=SEED))
        m.fit(design(tr,k),y);models[k]=m
    def predict(rr):
        return {"climatology":climatology(tr,y,rr),**{k:m.predict_proba(design(rr,k))[:,1] for k,m in models.items()}}
    sp,tp=predict(se),predict(te);sd=[r["day"] for r in se];td=[r["day"] for r in te]
    cut={k:choose(sy,p,sd) for k,p in sp.items()}
    out.update(status="retrospective_only",selection={k:scores(sy,p,cut[k]) for k,p in sp.items()},
               test={k:scores(ty,p,cut[k]) for k,p in tp.items()},subgroups={},paired={})
    masks={"dry_past_60":np.array([r["dry"] for r in te]),"wet_past_60":np.array([not r["dry"] for r in te])}
    for src in sorted({r["source"] for r in te}):masks[src]=np.array([r["source"]==src for r in te])
    if threshold==.5:
        for name,mask in masks.items():
            out["subgroups"][name]={k:scores(ty[mask],p[mask],cut[k]) for k,p in tp.items()}
    for k in KINDS[1:]:
        a,b=tp["state"],tp[k]
        pair={"brier_gain":float(np.mean((a-ty)**2-(b-ty)**2)),
              "ap_gain":float(average_precision_score(ty,b)-average_precision_score(ty,a)),
              "auc_gain":float(roc_auc_score(ty,b)-roc_auc_score(ty,a))}
        if threshold==.5:
            for width in (7,14):pair[f"block_{width}d"]=paired(ty,a,b,td,width,full=k in ("wind","combined"))
        out["paired"][k]=pair
    return out

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();daily,issues,bins,qc,recon,quarantine=collect(a.drive,a.release,a.checkpoint)
    if qc["accepted_days"]<600:raise ValueError("same-header archive below expected support")
    r={"schema":"wawp-phase5r3d-fixed-clock-v1","status":"retrospective_no_promotion","qc":dict(qc),
       "harmonic_training_days":len(daily),"hourly_reconciliation":recon,"quarantined_months":quarantine,"horizons":{},
       "notes":["Strict explicit-degree same-header training Jan-Sep 2025, threshold selection Oct-Dec 2025, test 2026; WITA split, 64-minute past and future horizon boundary purge. 2026 reused, not independent confirmation.",
                "Fixed quarter-hour issue grid, candidate future rainfall from complete hourly-verified 15-minute bins; never select issue relative to known onset. Future QC conditions availability, not features. No inference outside complete cases.",
                "State includes clock, temperature, dewpoint, RH, QNH, speed, 5-minute wind vector, past 15/60-minute candidate rain. Past rain reconstructed causally from available counter readings only, independent of future-hour validation.",
                "Fixed logistic C=1, same cohort for all models per horizon/threshold. Monthly same-header tide reference fitted only on training days, annual fallback; no evaluation refit. Primary >=0.5 mm, sensitivity >=0.1 and >=1.5 mm; experimental not aviation criteria.",
                "Climatology month/quarter-hour smoothed training rate. Thresholds selected by CSI on chronological selection only; no test tuning. Conditional dry/wet and provenance subsets primary only; no threshold refitting.",
                "Paired 7/14-day block intervals on primary Brier gains versus state, AP/AUC gains for wind and combined. Overlapping outcomes not independent; no multiple-testing correction. No operational models saved, no raw observations published."]}
    for h in HORIZONS:
        rows,c=assemble(daily,issues,bins,h)
        r["horizons"][str(h)]={"coverage":c,"targets":{}}
        for q in THRESHOLDS:
            v=experiment(rows,q);r["horizons"][str(h)]["targets"][str(q)]=v
            print(json.dumps({"horizon":h,"rain_threshold_mm":q,**v},allow_nan=False),flush=True)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="horizons"},allow_nan=False),flush=True)
if __name__=="__main__":main()
