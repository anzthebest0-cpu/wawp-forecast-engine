"""Joint-state rolling-origin calibration replay; research only.
Private archive adapters are inert unless explicitly called by an authorized custodian.
Historical chronology is an approximation, not proof of original availability.
"""
from collections import defaultdict
from datetime import timedelta,timezone,datetime
import math,random
from scripts.research_astra_clock_v2 import utc,number
from scripts.research_astra_calibration import coherent,rh
LOCAL=timezone(timedelta(hours=8))
METHODS=("raw","hour30_independent","hour30_cap","hour30_log_depression")
def local_day(t):return utc(t).astimezone(LOCAL).date()
def local_hour(t):return utc(t).astimezone(LOCAL).hour
def paired_interval(losses,width=14,reps=5000,seed=20261213):
    groups=defaultdict(list)
    for t,d in losses:groups[local_day(t).toordinal()//width].append(d)
    if len(groups)<8:return None
    blocks=[(sum(x),len(x)) for x in groups.values()]
    rng=random.Random(seed);vals=[]
    for _ in range(reps):
        s=n=0
        for a,k in rng.choices(blocks,k=len(blocks)):s+=a;n+=k
        vals.append(s/n)
    vals.sort()
    return {"blocks":len(blocks),"replicates":reps,"interval":[vals[int(.025*(reps-1))],vals[int(.975*(reps-1))]]}
def correction(past,hour):
    if len(past)<100 or len({local_day(x["valid"]) for x in past})<15:return None
    cell=[x for x in past if local_hour(x["valid"])==hour]
    active=len({local_day(x["valid"]) for x in cell})>=10
    if not active:cell=past
    n=len(cell);bias=[0.,0.,0.,0.]
    for x in cell:
        d=coherent(x["T"],x["Td"]);o=coherent(x["obs_T"],x["obs_Td"])
        for i,v in enumerate((x["T"]-x["obs_T"],x["Td"]-x["obs_Td"],d-o,math.log1p(d)-math.log1p(o))):bias[i]+=v/n
    return {"bias":bias,"active_local_hour":active}
def predict(t,td,fit):
    d=coherent(t,td);bt,bd,bdep,blog=fit["bias"]
    raw=(t,td);tc=max(-50.,min(55.,t-bt));dc=max(-50.,min(55.,td-bd))
    # Additive depression and cap are redundant on identical rows before bounds.
    # Use the cap as the primary comparator, log-depression as a distinct fixed candidate.
    logd=max(0.,min(math.log1p(105.),math.log1p(d)-blog))
    joint=max(-50.,tc-math.expm1(logd))
    return dict(zip(METHODS,(raw,(tc,dc),(tc,min(tc,dc)),(tc,joint))))
def replay(rows,evaluation_start):
    """Past-only init/valid chronology, common joint T/Td rows. No fabricated receipts."""
    groups=defaultdict(list);keys=set()
    for x in rows:
        i,v=utc(x["init"]),utc(x["valid"]);band=x["band"]
        if i>=v or i.hour not in (0,12) or i.minute or i.second or i.microsecond:raise ValueError("cycle")
        key=(i,v)
        if key in keys:raise ValueError("duplicate cycle/valid")
        keys.add(key)
        coherent(x["T"],x["Td"]);coherent(x["obs_T"],x["obs_Td"])
        groups[band].append(dict(x,init=i,valid=v))
    out=[];start=utc(evaluation_start)
    for band,all_rows in groups.items():
        by_init=defaultdict(list)
        for x in all_rows:by_init[x["init"]].append(x)
        for i,current in sorted(by_init.items()):
            if i<start:continue
            cutoff=i-timedelta(hours=1)
            past=[x for x in all_rows if x["init"]<i and cutoff-timedelta(days=30)<x["valid"]<=cutoff]
            fits={h:correction(past,h) for h in {local_hour(x["valid"]) for x in current}}
            for x in current:
                f=fits[local_hour(x["valid"])]
                if f is None:continue
                out.append(dict(x,predictions=predict(x["T"],x["Td"],f),active=f["active_local_hour"]))
    return out
def summarize(rows):
    """Only aggregate outputs; derived RH compared with RH derived from observed T/Td."""
    n=len(rows);days=len({local_day(x["valid"]) for x in rows})
    if n<100 or days<15:return {"status":"insufficient_support","scores":None}
    out={"status":"retrospective_only","n":n,"days":days,"unique_valid_hours":len({x["valid"] for x in rows}),"active_hour_pairs":sum(x["active"] for x in rows),"scores":{}}
    for k in METHODS:
        et=[];ed=[];er=[];invalid=0
        for x in rows:
            t,d=x["predictions"][k];ot,od=x["obs_T"],x["obs_Td"]
            et.append(abs(t-ot));ed.append(abs(d-od))
            if d>t:invalid+=1;continue
            er.append(abs(rh(t,d)-rh(ot,od)))
        q={"T_mae":sum(et)/n,"Td_mae":sum(ed)/n,"Td_above_T":invalid,"derived_RH_mae_pp":sum(er)/n if not invalid else None}
        if k!="raw":
            q["T_paired_14d_gain_ci"]=paired_interval([(x["valid"],abs(x["T"]-x["obs_T"])-e) for x,e in zip(rows,et)])
            q["Td_paired_14d_gain_ci"]=paired_interval([(x["valid"],abs(x["Td"]-x["obs_Td"])-e) for x,e in zip(rows,ed)])
        out["scores"][k]=q
    return out
def analyze(rows,evaluation_start):
    z=replay(rows,evaluation_start)
    wet=lambda x: number(x.get("rain_mm")) and x["rain_mm"]>=1.5
    dry=lambda x: number(x.get("rain_mm")) and 0<=x["rain_mm"]<1.5
    return {"schema":"wawp-joint-calibration-development-v1","historical_receipt_verified":False,
            "all":summarize(z),"wet_observed_ge1_5":summarize([x for x in z if wet(x)]),"non_event":summarize([x for x in z if dry(x)]),
            "unknown_rain":summarize([x for x in z if not wet(x) and not dry(x)]),
            "by_band":{k:summarize([x for x in z if x["band"]==k]) for k in sorted({x["band"] for x in z})}}
def rows_from_approved_archives(historical,obs_folder,checkpoint=None):
    # Never called by CI. Custodian must independently authorize processing and verify scope.
    from src.retrospective_calibration import pair_matrix,LEADS
    from src.retrospective_verification import load_runs,observation_at
    from src.retrospective_observations import read_extended_obs
    obs,_=read_extended_obs(obs_folder,checkpoint)
    runs,planned,_,_=load_runs(historical,min(obs),max(obs))
    rows=[]
    for band,(low,high) in LEADS.items():
        T={(i,v):(y,p[-1]) for i,v,y,p in pair_matrix(runs,planned,obs,"temperature_2m",low,high)}
        D={(i,v):(y,p[-1]) for i,v,y,p in pair_matrix(runs,planned,obs,"dew_point_2m",low,high)}
        for i,v in sorted(T.keys()&D.keys()):
            ot,t=T[i,v];od,d=D[i,v]
            try:coherent(t,d);coherent(ot,od)
            except ValueError:continue
            rows.append(dict(init=i,valid=v,band=band,T=t,Td=d,obs_T=ot,obs_Td=od,rain_mm=observation_at(obs,v,"precipitation")))
    return rows
