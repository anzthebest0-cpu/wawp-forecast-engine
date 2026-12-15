"""Offline rainfall verification contract, using fabricated fixtures only.
No acquisition, scheduler, persistence, witness, or real scoring entry point.
"""
from collections import Counter
from datetime import timedelta
import math
import numpy as np
from scripts.research_hour30_offline_validation import cycle,utc,H,LOCAL
from scripts.research_exact_cycle_rain_candidates import ENDS,Q,WEIGHTS,number,dist

def slots(cycles):
    keys=[(cycle(i),l) for i in cycles for l in ENDS]
    if len(set(keys))!=len(keys):raise ValueError("duplicate schedule")
    return keys

def crps(values,weights,obs):
    v=np.asarray(values,float);w=np.asarray(weights,float)
    if v.ndim!=1 or v.shape!=w.shape or len(v)==0 or not np.isfinite(v).all() or not np.isfinite(w).all() or np.any(v<0) or np.any(w<0) or not np.isclose(w.sum(),1,atol=1e-10,rtol=0):
        raise ValueError("distribution")
    ix=np.argsort(v);v=v[ix];w=w[ix]
    return float(np.dot(w,np.abs(v-obs))-np.dot(w,v*(np.cumsum(w)-w)-(np.cumsum(w*v)-w*v)))

def season_day(t):
    # Leap day mapped to Feb28 on the fixed 365-day calendar.
    from datetime import date
    t=utc(t).astimezone(LOCAL);return date(2001,t.month,min(t.day,28) if t.month==2 else t.day).timetuple().tm_yday

def climate(history,end,cutoff):
    """Causal prior-year AWOS baseline; caller-declared timestamps only.
    Complete direct 6h labels, same WITA end hour +/-30 calendar days.
    Conditional wet amounts pooled from the prior-year-cutoff archive.
    """
    from datetime import datetime,timezone
    end=utc(end);cutoff=utc(cutoff)
    year=datetime(end.year,1,1,tzinfo=timezone.utc);edge=min(year,cutoff)
    rows={}
    for r in history:
        v=utc(r["end"])
        if v>=edge or r.get("qc") is not True:continue
        if utc(r["start"])!=v-6*H or v.hour%6 or v.minute or v.second or v.microsecond or r.get("unit")!="mm":raise ValueError("AWOS interval")
        if not v<=utc(r["receipt"])<=edge or not number(r["obs"],0,3000):continue
        if v in rows:raise ValueError("duplicate climatology label")
        rows[v]=r["obs"]
    near=[]
    for v,y in rows.items():
        d=abs(season_day(v)-season_day(end))
        if v.astimezone(LOCAL).hour==end.astimezone(LOCAL).hour and min(d,365-d)<=30:near.append(y)
    wet=[y for y in rows.values() if y>=Q]
    if not near:return None
    p=(sum(y>=Q for y in near)+.5)/(len(near)+1)
    return {"p":p,"n":len(near),"hurdle":dist(p,wet,Q) if len(wet)>=30 else None}

def verify_fixture(cycles,issues,labels,now):
    """Scheduled denominator and separate candidate comparison masks.
    Each issue is a synthetic record with a declared fixture seal.
    No trusted time or actual receipt proof is implied.
    """
    now=utc(now);planned=slots(cycles);ps=set(planned);f={};lab={}
    for r in issues:
        i=cycle(r["init"]);l=r["lead"];k=i,l;v=i+l*H
        if k not in ps or k in f or r.get("synthetic") is not True:raise ValueError("issue identity")
        if not i+8*H<=utc(r["issued"])<=utc(r["sealed"])<=i+8*H+timedelta(minutes=20) or utc(r["sealed"])>=v-6*H or utc(r["sealed"])>now:raise ValueError("late seal")
        if r.get("status") not in ("offline_calculation","abstained"):raise ValueError("issue state")
        for field in ("raw_vote","adaptive","moisture_matched_baseline","moisture","climatology"):
            p=r.get(field)
            if p is not None and not number(p,0,1):raise ValueError("probability")
        if r.get("status")=="abstained" and any(r.get(k) is not None for k in ("raw_vote","adaptive","moisture_matched_baseline","moisture","climatology","hurdle","raw_dist","climate_dist")):raise ValueError("abstention contains forecast")
        f[k]=r
    ends={i+l*H for i,l in planned}
    for r in labels:
        v=utc(r["end"])
        if v not in ends or v in lab or r.get("synthetic") is not True or r.get("qc") is not True:raise ValueError("label identity")
        if r.get("unit")!="mm" or utc(r["start"])!=v-6*H or not v<=utc(r["receipt"])<=now or not number(r["obs"],0,3000):raise ValueError("label eligibility")
        lab[v]=r
    counts=Counter(dict(expected=len(planned),not_due=0,absent=0,abstained=0,pending_label=0,missing_label=0,matched=0))
    pairs={k:[] for k in ("adaptive_vs_raw","adaptive_vs_climatology","moisture_vs_matched","hurdle_vs_raw","hurdle_vs_climatology")}
    fallback=0
    for i,l in planned:
        v=i+l*H
        if now<i+8*H+timedelta(minutes=20):counts["not_due"]+=1;continue
        r=f.get((i,l))
        if r is None:counts["absent"]+=1;continue
        if r["status"]=="abstained":counts["abstained"]+=1;continue
        if r.get("adaptive") is None and r.get("raw_vote") is not None:fallback+=1
        if now<v:counts["pending_label"]+=1;continue
        if v not in lab:counts["missing_label"]+=1;continue
        counts["matched"]+=1;obs=lab[v]["obs"];y=int(obs>=Q);censored=obs if y else 0.
        for key,a,b in (("adaptive_vs_raw","adaptive","raw_vote"),("adaptive_vs_climatology","adaptive","climatology"),("moisture_vs_matched","moisture","moisture_matched_baseline")):
            if r.get(a) is not None and r.get(b) is not None:pairs[key].append((v,y,(r[b]-y)**2-(r[a]-y)**2))
        h=r.get("hurdle")
        if h is not None:
            av=crps(h["values"],h["weights"],censored)
            if r.get("adaptive") is None or not math.isclose(sum(w for x,w in zip(h["values"],h["weights"]) if x>=Q),r["adaptive"],abs_tol=1e-9):raise ValueError("hurdle occurrence mismatch")
            for key,k in (("hurdle_vs_raw","raw_dist"),("hurdle_vs_climatology","climate_dist")):
                if r.get(k) is not None:
                    b=r[k];pairs[key].append((v,y,crps(b["values"],b["weights"],censored)-av))
    assert sum(v for k,v in counts.items() if k!="expected")==counts["expected"]
    return {"status":"synthetic_only","counts":dict(counts),"fallback_slots":fallback,
        "comparisons":{k:{"pairs":len(z),"unique_ends":len({x[0] for x in z}),"wet_ends":len({x[0] for x in z if x[1]}),"mean_gain":sum(x[2] for x in z)/len(z) if z else None} for k,z in pairs.items()}}

def selftest():
    i=cycle("2030-07-01T00:00:00+00:00");j=i+12*H;v=i+18*H
    assert abs(crps([0,2],[.5,.5],1)-.5)<1e-12
    h={"values":[0.,2.],"weights":[.7,.3]}
    f=dict(init=i,lead=18,synthetic=True,issued=i+8*H,sealed=i+8*H,status="offline_calculation",
        raw_vote=.5,adaptive=.3,moisture_matched_baseline=.3,moisture=.2,climatology=.4,hurdle=h,raw_dist={"values":[0.,2.],"weights":[.5,.5]},climate_dist={"values":[0.,2.],"weights":[.6,.4]})
    lab=dict(synthetic=True,qc=True,unit="mm",start=v-6*H,end=v,receipt=v+H,obs=0.)
    second=dict(f,init=j,lead=30,issued=j+8*H,sealed=j+8*H,adaptive=None,moisture=None,moisture_matched_baseline=None,hurdle=None)
    a=verify_fixture([i,j],[f,second],[lab],j+60*H)
    assert a["counts"]["expected"]==12 and a["counts"]["matched"]==1 and a["counts"]["missing_label"]==1 and a["fallback_slots"]==1
    assert a["comparisons"]["adaptive_vs_raw"]["pairs"]==1 and a["comparisons"]["hurdle_vs_climatology"]["pairs"]==1
    assert verify_fixture([i],[f],[],i+9*H)["counts"]["pending_label"]==1
    for ff,ll in (([f,f],[lab]),([dict(f,sealed=i+9*H)],[lab]),([f],[dict(lab,receipt=v-H)])):
        try:verify_fixture([i],ff,ll,i+60*H)
        except ValueError:pass
        else:raise AssertionError("invalid fixture accepted")
    history=[]
    for d in range(40):
        t=cycle("2029-06-15T12:00:00+00:00")+d*24*H
        history.append(dict(end=t,start=t-6*H,receipt=t+H,obs=2.,qc=True,unit="mm"))
    b=climate(history,v,i-H)
    assert b is not None and 0<b["p"]<1 and b["hurdle"] is not None
    assert climate([],v,i-H) is None
    print("PASS: planned denominator, separate paired masks, fallback, missing/late/duplicate rejection, exact CRPS and prior-year AWOS climatology. Synthetic only.")
if __name__=="__main__":selftest()
