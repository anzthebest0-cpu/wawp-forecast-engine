"""Offline exact-cycle rainfall candidate calculations. Declared times are not trusted receipts.
No network, scheduler, storage, production hook, or actual forecast issuance.
"""
from datetime import timedelta
from collections import Counter
import math
import numpy as np
from scipy.special import expit,logit
from scipy.optimize import brentq
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from scripts.research_hour30_offline_validation import CORE, H, LOCAL, cycle, utc


ENDS=(18,24,30,36,42,48)
Q=1.
WEIGHTS=np.array([.5 if m.startswith("ECMWF_") else 1. for m in CORE])/6

def dist(p,wet,q):
    """Same empirical atom construction as the pinned historical hurdle.
    Keep this offline adapter independent of historical ML experiment imports."""
    wet=np.asarray(wet,dtype=float)
    if wet.ndim!=1 or len(wet)==0 or not np.isfinite(wet).all() or np.any(wet<q) or not 0<=p<=1:
        raise ValueError("Invalid hurdle")
    v,c=np.unique(wet,return_counts=True)
    return np.r_[0.,v],np.r_[1-p,p*c/c.sum()]

def number(x,lo,hi):
    return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi

def block(init,lead,issue,records):
    """Require six explicitly interval-ending hourly amounts per core member.
    Native/source validation flags and receipt fields are supplied by upstream,
    not authenticated by this arithmetic adapter.
    """
    init=cycle(init);issue=utc(issue)
    if lead not in ENDS or not init+8*H<=issue<=init+8*H+timedelta(minutes=20):raise ValueError("slot/deadline")
    end=init+lead*H;keys={(m,end-j*H) for m in CORE for j in range(6)};rows={}
    for r in records:
        m=r["model"];v=utc(r["end"]);k=m,v
        if k not in keys or k in rows:raise ValueError("unexpected/duplicate member interval")
        if cycle(r["init"])!=init or utc(r["start"])!=v-H or r.get("unit")!="mm":raise ValueError("interval identity")
        if r.get("original_cycle") is not True or r.get("native_interval_verified") is not True or r.get("qc") is not True:raise ValueError("source eligibility")
        if not init<=utc(r["first_receipt"])<=issue or not number(r["rain_mm"],0,500):raise ValueError("late/invalid member")
        rows[k]=r
    if set(rows)!=keys:raise ValueError("incomplete common block")
    amounts=np.array([sum(rows[m,end-j*H]["rain_mm"] for j in range(6)) for m in CORE])
    vote=float(WEIGHTS@(amounts>=Q));mean=float(WEIGHTS@amounts)
    wet=[]
    for j in range(6):
        r=rows["UKMO_GLOBAL_10KM",end-j*H]
        t,d,rh=r.get("temperature"),r.get("dewpoint"),r.get("humidity")
        if not (number(t,-20,60) and number(d,-50,40) and number(rh,0,100) and d<=t+.5):break
        wet.append((max(0,t-d),rh))
    moisture=np.mean(wet,axis=0).tolist() if len(wet)==6 else None
    return {"init":init,"end":end,"lead":lead,"issue":issue,"amounts":amounts.tolist(),"x":[vote,math.log1p(mean)],"moisture":moisture}

def weights(rows):
    counts=Counter(r["end"] for r in rows)
    return np.array([1/counts[r["end"]] for r in rows])

def supported(rows):
    wet={r["end"] for r in rows if r["obs"]>=Q};dry={r["end"] for r in rows if r["obs"]<Q}
    return len(rows)>=100 and len(wet)>=20 and len(dry)>=20 and len({v.astimezone(LOCAL).date() for v in wet})>=10

def training_rows(history,origin):
    """Reconstruct each past block from declared original records, never from
    precomputed stitched features. Monthly cutoff is conservative init-1h."""
    cutoff=origin-H;seen=set();labels={};out=[]
    for r in history:
        i=cycle(r["init"]);l=r["lead"];v=i+l*H
        if (i,l) in seen:raise ValueError("duplicate historical slot")
        seen.add((i,l))
        if i>=origin or v>cutoff:continue
        if r.get("label_qc") is not True or not number(r.get("obs"),0,3000):continue
        if not v<=utc(r["label_receipt"])<=cutoff:continue
        if utc(r["label_start"])!=v-6*H or utc(r["label_end"])!=v or r.get("label_unit")!="mm":raise ValueError("label interval")
        if v in labels and labels[v]!=r["obs"]:raise ValueError("conflicting labels for valid end")
        labels[v]=r["obs"]
        try:b=block(i,l,r["issue"],r["records"])
        except (ValueError,KeyError,TypeError):continue
        b["obs"]=r["obs"];out.append(b)
    return out

def probability(train,recent,current,moisture=False):
    if not supported(train) or not supported(recent):return None
    def x(rows):
        return np.asarray([r["x"]+(r["moisture"] if moisture else []) for r in rows],float)
    def y(rows):return np.asarray([r["obs"]>=Q for r in rows],int)
    w=weights(train);rw=weights(recent)
    # Transfer sensitivity: equal-valid-end weights, fixed ridge C=1.
    # This differs from the stitched equal-row experiment; not a frozen recipe.
    model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,solver="lbfgs"))
    model.fit(x(train),y(train),standardscaler__sample_weight=w,logisticregression__sample_weight=w)
    p=model.predict_proba(x(recent))[:,1];z=logit(np.clip(p,1e-6,1-1e-6))
    shift=brentq(lambda d:float(np.dot(rw,expit(z+d)-y(recent))+d),-20,20)
    a=model.predict_proba(x([current]))[0,1]
    return float(expit(logit(np.clip(a,1e-6,1-1e-6))+shift))

def candidate_cycle(init,issue,blocks_by_end,history):
    """Return six expected research slots, explicit abstentions/fallback.
    No official forecasts; caller must arrange independent custody separately.
    """
    init=cycle(init);issue=utc(issue);origin=init.replace(day=1,hour=0)
    prior=training_rows(history,origin);edge=origin-90*24*H
    older=[r for r in prior if r["end"]<edge];recent=[r for r in prior if r["end"]>=edge]
    out=[]
    for lead in ENDS:
        r={"lead":lead,"status":"abstained","raw_vote":None,"adaptive":None,"moisture_matched_baseline":None,"moisture":None,"hurdle":None}
        try:b=block(init,lead,issue,blocks_by_end.get(lead,[]))
        except (ValueError,KeyError,TypeError):
            r["reason"]="source_or_deadline";out.append(r);continue
        r["raw_vote"]=b["x"][0]
        a=probability(older,recent,b)
        r.update(status="offline_calculation",adaptive=a,adaptive_fallback_raw=a is None)
        if b["moisture"] is not None:
            o=[x for x in older if x["moisture"] is not None];n=[x for x in recent if x["moisture"] is not None]
            r["moisture_matched_baseline"]=probability(o,n,b)
            r["moisture"]=probability(o,n,b,True)
        # Hurdle uses the primary occurrence probability, not untested augmented distribution.
        wet={x["end"]:x["obs"] for x in prior if x["obs"]>=Q}
        if a is not None and len(wet)>=30 and len({v.astimezone(LOCAL).date() for v in wet})>=10:
            v,w=dist(a,np.asarray(list(wet.values())),Q)
            r["hurdle"]={"values":v.tolist(),"weights":w.tolist(),"p_ge_1":float(w[v>=Q].sum()),"mean_censored":float(v@w)}
        out.append(r)
    return out

def fixture(i,l,wet):
    e=i+l*H;issue=i+8*H
    return [{"model":m,"init":i,"start":e-(j+1)*H,"end":e-j*H,"unit":"mm",
        "original_cycle":True,"native_interval_verified":True,"qc":True,"first_receipt":issue,
        "rain_mm":(.5 if wet else 0.),"temperature":30.,"dewpoint":(27. if wet else 21.),"humidity":(85. if wet else 55.)}
        for m in CORE for j in range(6)]

def selftest():
    v,w=dist(.3,[1.,2.,2.],1.);assert np.allclose(v,[0.,1.,2.]) and np.allclose(w,[.7,.1,.2])
    i=cycle("2030-07-01T00:00:00+00:00");r=fixture(i,18,True);b=block(i,18,i+8*H,r)
    assert abs(b["x"][0]-1)<1e-12 and b["moisture"]==[3.,85.]
    for bad in (r[:-1],r+[r[0]], [dict(r[0],first_receipt=i+9*H)]+r[1:]):
        try:block(i,18,i+8*H,bad)
        except ValueError:pass
        else:raise AssertionError("invalid input accepted")
    history=[]
    for day in range(3,150):
        j=i-day*24*H
        for l in ENDS:
            e=j+l*H;wet=(int(e.timestamp())//21600)%3==0
            history.append({"init":j,"lead":l,"issue":j+8*H,"records":fixture(j,l,wet),"obs":3. if wet else 0.,
                 "label_qc":True,"label_start":e-6*H,"label_end":e,"label_unit":"mm","label_receipt":e+H})
    current={l:fixture(i,l,l%12==0) for l in ENDS}
    out=candidate_cycle(i,i+8*H,current,history)
    assert len(out)==6 and all(x["adaptive"] is not None and x["moisture"] is not None and x["hurdle"] is not None for x in out)
    assert all(abs(x["hurdle"]["p_ge_1"]-x["adaptive"])<1e-10 for x in out)
    assert all(x["adaptive"] is None and x["adaptive_fallback_raw"] for x in candidate_cycle(i,i+8*H,current,[]))
    assert all(x["status"]=="abstained" for x in candidate_cycle(i,i+9*H,current,history))
    print("PASS: six slots; family weights; complete blocks; late/duplicate rejection; matched adaptive and moisture fits; normalized hurdle; support fallback. Synthetic only.")
if __name__=="__main__":selftest()
