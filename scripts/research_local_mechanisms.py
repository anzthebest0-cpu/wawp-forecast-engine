"""5R3B/C: circulation proxies and matched multivariate rainfall disturbances.
Read-only archive; one pass, aggregate output only; no causal or forecast skill claim.
"""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math,statistics as st,random
from pathlib import Path
from scripts.audit_full_minute_archive import DAY,days,index,read_day,sha,checkpoint_rain,original_hourly
from scripts.reconcile_hourly_originals import reconcile
from scripts.audit_minute_rain_reconstruction import inspect
from scripts.research_pressure_tides import fit_daily,fit_reference,expected_change
H=dt.timedelta(hours=1);M=dt.timedelta(minutes=1);WITA=8*H
AXES=(240,270,300) # FROM-bearing axis, not a verified local coastline normal
LEADS=(-60,-30,-15,0,15,30,60)
FIELDS=("QNH","T","Td","RH","spread","WS","u","v","vector_change")
SEED=20261211

def vector(ws,wd):
    if ws is None:return None
    if ws==0:return (0.,0.)
    if wd is None or not 0<wd<=360:return None
    a=math.radians(wd)
    return (-ws*math.sin(a),-ws*math.cos(a))

def mean_vector(get,m,n):
    uv=[vector(get(i,"WS"),get(i,"WD")) for i in range(m-n+1,m+1)]
    if any(x is None for x in uv):return None
    return tuple(st.mean(r[j] for r in uv) for j in (0,1))

def projection(uv,axis):
    a=math.radians(axis)
    return -uv[0]*math.sin(a)-uv[1]*math.cos(a)

def regime(v,threshold=2.):
    return 1 if v>=threshold else -1 if v<=-threshold else 0

def transitions(seq):
    """Require 3 consecutive quarter-hour regimes; neutral gaps allowed.
    First sustained opposite regime after earlier sustained regime, not causation.
    """
    seen=set();out={}
    for i in range(len(seq)-2):
        x=seq[i]
        if x and seq[i:i+3]==[x]*3:
            if -x in seen:
                k="toward_land_proxy" if x==1 else "toward_sea_proxy"
                if k not in out:out[k]=(i+1)*15
            seen.add(x)
    return out

def delta(get,m,w=30,wind=False):
    old=m-w
    out={}
    for f in ("QNH","T","Td","RH","WS"):
        a,b=get(old,f),get(m,f)
        if a is not None and b is not None:out[f]=b-a
    if "T" in out and "Td" in out:out["spread"]=out["T"]-out["Td"]
    if wind:
        a,b=mean_vector(get,old,5),mean_vector(get,m,5)
        if a is not None and b is not None:
            out["u"]=b[0]-a[0];out["v"]=b[1]-a[1]
            out["vector_change"]=math.hypot(out["u"],out["v"])
    return out

def match_rank(v,controls):
    return (sum(x<v-1e-9 for x in controls)+.5*sum(abs(x-v)<=1e-9 for x in controls))/len(controls)

def conditional_ci(records,days):
    # Resample calendar blocks of event dates; controls held fixed.
    if len({d for d,_,_ in records})<20:return None
    bins=co.defaultdict(list)
    for d,diff,rank in records:bins[d.toordinal()//days].append((diff,rank))
    blocks=list(bins.values())
    if len(blocks)<8:return None
    rng=random.Random(SEED+days);r=[]
    for _ in range(300):
        sample=[x for _ in blocks for x in rng.choice(blocks)]
        r.append((st.median(x[0] for x in sample),st.mean(x[1] for x in sample)))
    return {"event_blocks":len(blocks),"replicates":len(r),
            "median_difference_95pct":[sorted(x[0] for x in r)[7],sorted(x[0] for x in r)[292]],
            "rank_95pct":[sorted(x[1] for x in r)[7],sorted(x[1] for x in r)[292]]}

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
        return (r,e) if ok and len(u)==11 and u[7]=="hPa" and u[9]=="mm" else ({},None)
    qc=co.Counter();daily=[];circ=co.defaultdict(dict);strata=co.defaultdict(lambda:[[],[],[]])
    # Labels: 0=dry control, 1=light positive hour, 2=hour >=1.5 mm.
    archive=days();prev,pe={},None;cur,ce=read(archive[0])
    for i,day in enumerate(archive):
        nxt,ne=read(archive[i+1]) if i+1<len(archive) else ({},None)
        if ce is None:qc["unavailable_days"]+=1
        else:
            qc["accepted_days"]+=1
            start=dt.datetime.combine(day,dt.time())
            wind="|kt,deg,kt,deg," in ce
            def get(m,f):
                if m<0:return prev.get(m+1440,{}).get(f) if pe==ce else None
                if m>=1440:return nxt.get(m-1440,{}).get(f) if ne==ce else None
                return cur.get(m,{}).get(f)
            vals=[((m+480)%1440,get(m,"QNH")) for m in range(0,1440,60) if get(m,"QNH") is not None]
            b=fit_daily(vals)
            if b is not None:daily.append((day,ce,b))
            if wind:
                for m in range(15,1441,15):
                    uv=mean_vector(get,m,15)
                    if uv is None:continue
                    local=start+m*M+WITA
                    ld=(local-M).date()
                    minute=((local.hour*60+local.minute-1)%1440)+1
                    circ[ld][minute]=(ce,uv)
            def add(anchor,kind,src,label):
                loc=start+anchor*M+WITA
                k=(kind,src,ce,loc.year,loc.month,loc.hour*60+loc.minute)
                vals=[delta(get,anchor+l,wind=wind) for l in LEADS]
                strata[k][label].append((loc.date(),vals))
                qc[kind+"_label_"+str(label)]+=1
            for end in range(60,1441,60):
                t=start+end*M
                vals=[hourly.get(t-j*H,(None,None)) for j in (0,1,2)]
                if any(v is None for v,s in vals) or len({s for v,s in vals})!=1:continue
                v,src=vals[0];p=vals[1][0];pp=vals[2][0]
                if p!=0 or pp!=0:continue
                if not all(get(end-j*60,"RA") is not None and abs(get(end-j*60,"RA")-x)<=.05 for j,(x,s) in enumerate(vals)):continue
                label=0 if v==0 else 1 if v<1.5 else 2
                # Dry controls must remain dry through the +60 min profile,
                # including later candidate bins. This is retrospective matching.
                if label==0:
                    later,ls=hourly.get(t+H,(None,None))
                    if later!=0 or ls!=src or get(end+60,"RA")!=0:continue
                add(end-60,"hourly_anchor",src,label)
                _,inc=inspect([get(end+j,"RA") for j in range(-60,1)],v,p)
                if inc is None:continue
                if label:
                    j=next(j for j in range(4) if sum(inc[15*j:15*(j+1)])>0)
                    add(end-60+15*j,"experimental_first_wet_bin",src,label)
                else:
                    for j in range(4):add(end-60+15*j,"experimental_first_wet_bin",src,0)
        prev,pe,cur,ce=cur,ce,nxt,ne
    return hourly,daily,circ,strata,qc,recon,sorted(all_original-set(months))

def circulation(hourly,circ):
    groups=co.defaultdict(co.Counter);times=co.defaultdict(list);support=co.Counter()
    for day,rr in sorted(circ.items()):
        support["days_with_wind_bins"]+=1
        if set(rr)!=set(range(15,1441,15)) or len({x[0] for x in rr.values()})!=1:
            support["incomplete_or_header_change"]+=1;continue
        start=dt.datetime.combine(day,dt.time())-WITA
        labels=[hourly.get(start+j*H,(None,None))[0] for j in range(1,25)]
        if any(v is None for v in labels):support["missing_hourly_rain"]+=1;continue
        wet="dry" if max(labels)==0 else "wet"
        support["complete_"+wet+"_days"]+=1
        uv=[rr[m][1] for m in range(15,1441,15)]
        for axis in AXES:
            for threshold in (1.,2.):
                seq=[regime(projection(x,axis),threshold) for x in uv]
                k=f"{day.year}|{day.month:02d}|{wet}|{axis}|{threshold:g}"
                c=groups[k];c["days"]+=1
                for m,x in enumerate(seq):
                    hour=(m*15)//60
                    c[f"hour_{hour:02d}_"+("positive" if x==1 else "negative" if x==-1 else "neutral")]+=1
                for name,t in transitions(seq).items():
                    c[name+"_days"]+=1;times[(k,name)].append(t)
    return {"support":dict(support),"groups":{k:{**v,**{name+"_median_minute":st.median(times[(k,name)]) for name in ("toward_land_proxy","toward_sea_proxy") if times[(k,name)]}} for k,v in sorted(groups.items())},
            "notes":["Only explicit-degree wind headers; complete 96 quarter-hour vector means and 24 hourly rain labels, calm vector zero, noncalm zero/missing direction withheld.",
                     "Projection is onto hypothetical flow-from 240/270/300 degree axes at 1/2 kt thresholds, not measured coastline normal. Positive = from westward sector. No sea-breeze causal identification.",
                     "Transition requires three consecutive quarter-hour bins of opposing regimes, with earlier sustained regime within same WITA day; neutral gaps allowed. Dry/wet is whole-day retrospective classification."]}

def disturbances(daily,strata):
    pooled=fit_reference([(d,e,b) for d,e,b in daily if d.year<=2024])
    strict=fit_reference([(d,e,b) for d,e,b in daily if d.year==2025])
    summary=co.defaultdict(list);joint=co.defaultdict(co.Counter);support=co.Counter()
    for k,(controls,light,events) in strata.items():
        kind,src,era,year,month,minute=k
        if not light and not events:continue
        # Only later years have a frozen harmonic reference. Earlier raw
        # matched results remain descriptive, separated by year/header.
        ref=pooled.get(("pooled",month)) or pooled.get(("pooled",0)) if year==2025 else (strict.get((era,month)) or strict.get((era,0))) if year==2026 else None
        for label,records in (("light",light),("ge1.5mm",events)):
            for day,profile in records:
                cc=[x for x in controls if x[0]!=day]
                if len({x[0] for x in cc})<5:
                    support["event_without_five_control_days"]+=1;continue
                support["matched_anchor_"+kind+"_"+label]+=1
                for i,lead in enumerate(LEADS):
                    event=profile[i]
                    key=(kind,src,str(year),label,str(lead))
                    for f,v in event.items():
                        cv=[(d,x[i][f]) for d,x in cc if f in x[i]]
                        if len({d for d,x in cv})<5:continue
                        a=[x for d,x in cv]
                        summary[key+(f,)].append((day,v-st.median(a),match_rank(v,a)))
                    if ref is None:continue
                    b,_=ref
                    def flag(r):
                        if not all(f in r for f in ("QNH","T","vector_change")):return None
                        p=r["QNH"]-expected_change(b,minute+lead,30)
                        return (p>=.2-1e-9 and r["T"]<=-.5+1e-9 and r["vector_change"]>=2.-1e-9)
                    ev=flag(event);cv=[(d,flag(x[i])) for d,x in cc];cv=[(d,x) for d,x in cv if x is not None]
                    if ev is None or len({d for d,x in cv})<5:continue
                    z=joint[key];z["events"]+=1;z["event_joint"]+=int(ev)
                    z["matched_control_fraction_sum"]+=sum(x for d,x in cv)/len(cv)
    out={}
    for k,rr in sorted(summary.items()):
        out["|".join(k)]={"events":len(rr),"event_days":len({x[0] for x in rr}),"median_event_minus_control":st.median(x[1] for x in rr),
                           "conditional_rank":st.mean(x[2] for x in rr),
                           "event_block_7d":conditional_ci(rr,7) if k[3]=="ge1.5mm" and k[4] in ("0","30") else None}
    return {"support":dict(support),"profiles":out,"joint": {"|".join(k):{"events":v["events"],"event_joint_fraction":v["event_joint"]/v["events"],"event_weighted_control_joint_fraction":v["matched_control_fraction_sum"]/v["events"]} for k,v in sorted(joint.items())},
            "notes":["30-minute changes ending at each lead relative to hourly issue or experimental first wet 15-minute bin start. Positive leads are diagnostics, never predictors. Two dry preceding hours; dry controls stay dry through the post-event profile. Light rain separate.",
                     "Exact anchor clock, year-month, header and provenance matching, >=5 other distinct control dates per field. Wind vectors require explicit degree units, 5 complete trailing minute vectors per endpoint.",
                     "Joint candidate flag uses frozen QNH harmonic residual >=0.2 hPa, cooling >=0.5 C and vector change >=2 kt, illustrative research thresholds, not aviation criteria. 2025 pooled reference, 2026 same-header only.",
                     "Intervals are exploratory event-block resampling with controls fixed; control uncertainty and multiple comparisons not captured. No predictive model or cold-pool attribution."]}

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();hourly,daily,circ,strata,qc,recon,quarantine=collect(a.drive,a.release,a.checkpoint)
    if qc.get("accepted_days",0)<1900:raise ValueError("archive below expected support")
    c=circulation(hourly,circ);d=disturbances(daily,strata)
    r={"schema":"wawp-phase5r3bc-local-mechanisms-v1","status":"exploratory_no_promotion","qc":dict(qc),"hourly_reconciliation":recon,"quarantined_months":quarantine,"circulation":c,"disturbances":d}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k not in ("circulation","disturbances")}),flush=True)
    print(json.dumps({"circulation_support":c["support"],"disturbance_support":d["support"],"notes":c["notes"]+d["notes"]}),flush=True)
    for k,v in c["groups"].items():print(json.dumps({"circulation_group":k,"counts":v}),flush=True)
    for k,v in d["profiles"].items():print(json.dumps({"profile_group":k,**v}),flush=True)
    for k,v in d["joint"].items():print(json.dumps({"joint_group":k,**v}),flush=True)
if __name__=="__main__":main()
