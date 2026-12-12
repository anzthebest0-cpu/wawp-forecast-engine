"""Development-only lag-matched local pressure recipe.
Three-minute feature lag and exact 65-row support, matching provisional v2 clock.
Do not activate live capture or claim historical first-receipt provenance.
"""
import collections,datetime as dt,math
from scripts import research_historical_robustness as h
from scripts.research_astra_joint_replay import paired_interval
from scripts.research_astra_clock_v2 import number
M=h.M;H=h.H;FIELDS=("T","Td","RH","QNH","WS","WD","RA")
LAG=3
def strict_features(get,target_minute,lag):
    if lag not in (0,LAG) or target_minute%15:raise ValueError("lag or issue")
    e=target_minute-lag
    # Check every field in the 65-minute window, not just historical endpoints.
    for m in range(e-64,e+1):
        f=[get(m,k) for k in FIELDS]
        if not all(number(v) for v in f):return None
        t,td,rh,p,ws,wd,ra=f
        if not (-50<=td<=t<=65 and 0<=rh<=100 and 850<=p<=1100 and 0<=ws<=150 and 0<=wd<=360 and 0<=ra<=500):return None
    return h.features(get,e)
def row(t,era,features,ticks,source):
    stage=h.split(t)
    if stage not in ("train","selection") or h.split(t-67*M)!=stage or h.split(t+H)!=stage:return None
    if ticks is None or not number(ticks) or ticks<0:return None
    state,p,w,thermo=features;loc=t+h.WITA;minute=loc.hour*60+loc.minute
    a=2*math.pi*minute/1440;b=2*math.pi*(loc.month-1)/12
    return dict(stage=stage,day=loc.date().isoformat(),month=loc.month,minute=minute,source=source,dry=state[-1]==0,rain_ticks=ticks,clock=[math.sin(a),math.cos(a),math.sin(2*a),math.cos(2*a),math.sin(b),math.cos(b)],state=state,pressure_raw=p,wind=w,thermo=thermo)
def pair(t,era,zero,lag,bins,hourly,direct=False):
    if zero is None or lag is None:return None
    if direct:
        if t.minute:return None
        amount,src=hourly.get(t+H,(None,None));old,prev=hourly.get(t,(None,None))
        if amount is None or old is None or src!=prev:return None
        ticks=h.ticks(amount)
    else:
        future=[bins.get(t+j*M) for j in (15,30,45,60)]
        if any(v is None for v in future) or any(v[1]!=era for v in future) or len({v[2] for v in future})!=1:return None
        ticks=sum(v[0] for v in future);src=future[0][2]
    a,b=row(t,era,zero,ticks,src),row(t,era,lag,ticks,src)
    return (a,b) if a is not None and b is not None else None
def collect_from_approved_archives(drive,release,checkpoint):
    """Inert adapter for later authorized runs, no networking or file output.
    Reuses historical source contracts; minute timing semantics still uncertified.
    """
    dm,rm=h.index(drive,h.DAY),h.index(release,h.DAY)
    months,_,all_original=h.reconcile(drive,release)
    hourly={t:(v,"checkpoint_legacy") for t,v in h.checkpoint_rain(checkpoint).items() if t.strftime("%Y%m") not in all_original}
    for p in months.values():hourly.update({t:(v,"original_hourly") for t,v in h.original_hourly(p).items()})
    def read(day):
        k=day.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if not p or (k in dm and k in rm and h.sha(dm[k])!=h.sha(rm[k])):return {},None
        try:r,_,e,ok=h.read_day(p,day)
        except UnicodeError:return {},None
        u=e.split("|")[-1].split(",")
        return (r,e) if ok and len(u)==11 and u[7]=="hPa" and u[9]=="mm" and "|kt,deg,kt,deg," in e else ({},None)
    archive=[d for d in h.days() if dt.date(2024,12,31)<=d<=dt.date(2026,1,1)]
    prev,pe={},None;cur,ce=read(archive[0]);issues=[];bins={};qc=collections.Counter()
    for i,day in enumerate(archive):
        nxt,ne=read(archive[i+1]) if i+1<len(archive) else ({},None)
        start=dt.datetime.combine(day,dt.time())
        def get(m,f):
            if m<0:return prev.get(m+1440,{}).get(f) if ce is not None and pe==ce else None
            if m>=1440:return nxt.get(m-1440,{}).get(f) if ce is not None and ne==ce else None
            return cur.get(m,{}).get(f) if ce is not None else None
        for m in range(0,1440,15):
            t=start+m*M;stage=h.split(t)
            if stage not in ("train","selection"):continue
            qc[stage+"_expected"]+=1
            if ce is None:continue
            a,b=strict_features(get,m,0),strict_features(get,m,LAG)
            if a is not None:qc[stage+"_zero_complete"]+=1
            if b is not None:qc[stage+"_lag_complete"]+=1
            if a is not None and b is not None:
                qc[stage+"_common_complete"]+=1;issues.append((t,ce,a,b))
        if ce is not None:
            for end in range(60,1441,60):
                t=start+end*M
                v,src=hourly.get(t,(None,None));p,ps=hourly.get(t-H,(None,None))
                if v is None or p is None or src!=ps:continue
                _,inc=h.inspect([get(end+j,"RA") for j in range(-60,1)],v,p)
                if inc is None:continue
                for j in range(4):
                    k=t-H+(j+1)*15*M
                    if k in bins:raise ValueError("duplicate bin")
                    bins[k]=(sum(inc[j*15:(j+1)*15]),ce,src)
        prev,pe,cur,ce=cur,ce,nxt,ne
    out={k:[] for k in ("60","direct_hourly_60")}
    for t,era,a,b in issues:
        for k in out:
            p=pair(t,era,a,b,bins,hourly,k=="direct_hourly_60")
            if p is not None:out[k].append(p)
    return out,dict(qc)
def compare(pairs):
    """Fixed logistic controls on common rows; selection only, no 2026 leaderboard."""
    kinds=("climatology","persistence","state","pressure_raw")
    result={}
    for i,name in enumerate(("zero_strict","lag3_strict")):
        rows=[p[i] for p in pairs];tr,se,_=h.partition(rows);y=h.labels(se,.5)
        if not h.eligible(se,y):return {"status":"insufficient_selection_support"}
        pr=h.fit_predict(tr,se,.5,kinds)
        if pr is None:return {"status":"insufficient_train_support"}
        z=h.group_metrics(se,.5,pr,"state")
        times=[dt.datetime.fromisoformat(r["day"]).replace(tzinfo=dt.timezone(h.WITA))+r["minute"]*M for r in se]
        losses=[(t,float((a-v)**2-(b-v)**2)) for t,a,b,v in zip(times,pr["state"],pr["pressure_raw"],y)]
        z["pressure_14d_gain_ci"]=paired_interval(losses)
        result[name]=z
    return {"status":"selection_development_only","strict_common_cohort":True,"results":result}
