"""Offline adapters for joint thermodynamic and local AWOS candidates.
No live access, authentic receipt proof, trained bundle persistence or issuance.
"""
from datetime import timedelta
import math
import numpy as np
from scripts.research_hour30_offline_validation import CORE,H,LOCAL,cycle,utc,band,family,bias_from_eligible,temp
from scripts.research_astra_clock_v2 import window,slot
from scripts.research_astra_lagged import strict_features
from scripts.research_historical_robustness import fit_predict

def dew(x):
    return type(x) in (int,float) and math.isfinite(x) and -50<=x<=55

def joint(members,dewpoints):
    t=family(members)
    if set(dewpoints)!=set(CORE) or any(not dew(dewpoints[m]) or dewpoints[m]>members[m] for m in CORE):raise ValueError("joint state")
    d=math.fsum(dewpoints[m]*(.5 if m.startswith("ECMWF_") else 1.) for m in CORE)/6
    return t,d

def thermodynamic(init,issue,lead,current,history):
    init=cycle(init);issue=utc(issue);lo,hi=band(lead)
    if not init+8*H<=issue<=init+8*H+timedelta(minutes=20):return {"status":"abstained","reason":"deadline"}
    try:t,d=joint(current["members"],current["dewpoints"])
    except (KeyError,ValueError,TypeError):return {"status":"abstained","reason":"joint_core"}
    cutoff=init-H;target=(init+lead*H).astimezone(LOCAL).hour
    et=[];ed=[];seen=set()
    for r in history:
        i=cycle(r["init"]);l=r["lead"];band(l);v=i+l*H
        if (i,l) in seen:raise ValueError("duplicate slot")
        seen.add((i,l))
        if not (lo<=l<=hi and i<init and cutoff-30*24*H<v<=cutoff):continue
        a=utc(r["forecast_receipt"]);b=utc(r["label_receipt"])
        if not i+8*H<=a<=i+8*H+timedelta(minutes=20) or not a<v<=b<=cutoff:continue
        if r.get("qc") is not True or not temp(r.get("obs")) or not dew(r.get("obs_td")) or r["obs_td"]>r["obs"]:continue
        try:rt,rd=joint(r["members"],r["dewpoints"])
        except (KeyError,ValueError,TypeError):continue
        local=v.astimezone(LOCAL);et.append((local.date(),local.hour,rt-r["obs"]));ed.append((local.date(),local.hour,rd-r["obs_td"]))
    ft=bias_from_eligible(et,target);fd=bias_from_eligible(ed,target)
    if ft is None or fd is None:return {"status":"abstained","reason":"support"}
    tc=max(-50,min(55,t-ft["bias_c"]));dc=max(-50,min(tc,d-fd["bias_c"]))
    rh=100*math.exp(17.625*dc/(243.04+dc)-17.625*tc/(243.04+tc))
    return {"status":"offline_calculation","raw_T":t,"raw_Td":d,"T":tc,"Td":dc,"derived_RH":rh,"fit":ft}

def local_fixture_candidate(t,records,freeze,training):
    """Existing clock intentionally accepts synthetic fixtures only.
    Training rows use existing fixed 2025 feature and label contract.
    No fitted artifacts or probabilities exported by test workflow.
    """
    _,t=slot("direct_hourly_60",t);rows=window(t,records,freeze)
    base=t.replace(hour=0,minute=0,second=0,microsecond=0);minute=t.hour*60
    def get(m,k):
        return rows.get(base+timedelta(minutes=m),{}).get("fields",{}).get(k)
    f=strict_features(get,minute,3)
    if f is None:return {"status":"abstained","reason":"incomplete_features"}
    loc=t.astimezone(LOCAL);m=loc.hour*60;angle=2*math.pi*m/1440;b=2*math.pi*(loc.month-1)/12
    state,pressure,_,_=f
    test={"month":loc.month,"minute":m,"clock":[math.sin(angle),math.cos(angle),math.sin(2*angle),math.cos(2*angle),math.sin(b),math.cos(b)],"state":state,"pressure_raw":pressure,"dry":state[-1]==0}
    if any(x.get("stage")!="train" for x in training):raise ValueError("fixed training partition")
    p=fit_predict(training,[test],.5,("climatology","persistence","state","pressure_raw"))
    if p is None:return {"status":"abstained","reason":"support"}
    return {"status":"synthetic_only","probabilities":{k:float(v[0]) for k,v in p.items()}}

def selftest():
    i=cycle("2030-07-01T00:00:00+00:00");rows=[]
    for day in range(3,25):
        j=i-day*24*H
        for l in range(12,25):
            v=j+l*H
            rows.append(dict(init=j,lead=l,forecast_receipt=j+8*H,label_receipt=v+H,
                members=dict.fromkeys(CORE,30.),dewpoints=dict.fromkeys(CORE,29.),obs=28.,obs_td=27.,qc=True))
    current=dict(members=dict.fromkeys(CORE,30.),dewpoints=dict.fromkeys(CORE,30.))
    a=thermodynamic(i,i+8*H,12,current,rows)
    assert a["T"]==28. and a["Td"]==28. and abs(a["derived_RH"]-100)<1e-10
    assert thermodynamic(i,i+9*H,12,current,rows)["status"]=="abstained"
    assert thermodynamic(i,i+8*H,12,current,[])["status"]=="abstained"
    t=i+12*H;e=t-timedelta(minutes=3)
    records=[dict(station="WAWP",schema="fixture-minute-v2",era="fixture",synthetic=True,
        valid=e-timedelta(minutes=j),first_receipt=e-timedelta(minutes=j),
        fields={"T":28.,"Td":25.,"RH":80.,"QNH":1010.,"WS":3.,"WD":270.,"RA":0.}) for j in range(65)]
    freeze={"status":"synthetic_fixture_only","time":t-2*H,"era":"fixture","station":"WAWP","schema":"fixture-minute-v2"}
    training=[]
    for day in range(60):
        for j in range(4):
            wet=j%2==0
            training.append({"stage":"train","day":(i-timedelta(days=day+100)).date().isoformat(),"month":3,"minute":480,
                "rain_ticks":10 if wet else 0,"dry":not wet,"clock":[0.]*6,"state":[28.,25.,80.,1010.,3.,3.,0.,0.,0.],
                "pressure_raw":[float(wet),0.,0.]})
    out=local_fixture_candidate(t,records,freeze,training)
    assert out["status"]=="synthetic_only" and all(0<=p<=1 for p in out["probabilities"].values())
    try:local_fixture_candidate(t,records[:-1],freeze,training)
    except ValueError:pass
    else:raise AssertionError("incomplete minute window accepted")
    print("PASS: joint Hour30 cap; late/support abstention; existing lag3 feature recipe and four synthetic local candidates; missing-minute rejection.")
if __name__=="__main__":selftest()
