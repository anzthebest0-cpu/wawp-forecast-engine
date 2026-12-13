"""Development-only joint calibration sensitivity, one common seven-feed cohort."""
from collections import defaultdict
from datetime import datetime,timedelta,timezone
import numpy as np
from scripts.research_astra_joint_replay import paired_interval,local_day
from src.retrospective_calibration import CORE,WEIGHTS,LEADS,pair_matrix
from src.retrospective_verification import load_runs,observation_at
from src.retrospective_observations import read_extended_obs
UTC=timezone.utc
WINDOWS=(14,30,60)
MEMBERS=(*CORE,"FAMILY_EQUAL")
def load(w):
    obs,_=read_extended_obs(w/"drive",w/"checkpoint.db.zst")
    runs,planned,conflicts,bundles=load_runs(w/"historical",min(obs),max(obs))
    out={}
    for band,(lo,hi) in LEADS.items():
        T={(i,v):(y,p) for i,v,y,p in pair_matrix(runs,planned,obs,"temperature_2m",lo,hi)}
        D={(i,v):(y,p) for i,v,y,p in pair_matrix(runs,planned,obs,"dew_point_2m",lo,hi)}
        rows=[]
        for i,v in sorted(T.keys()&D.keys()):
            ot,t=T[i,v];od,d=D[i,v]
            t=np.asarray(t,float);d=np.asarray(d,float)
            if not (-50<=od<=ot<=55) or not np.all((-50<=d)&(d<=t)&(t<=55)):continue
            rain=observation_at(obs,v,"precipitation")
            rows.append((i,v,ot,od,t,d,rain))
        out[band]=rows
    return out,dict(bundles=bundles,accepted=len(runs),planned=len(planned),conflicts=len(conflicts))
def pred(t,d,bias):
    tc=np.clip(t-bias[0],-50,55)
    cap=np.clip(d-bias[1],-50,tc)
    logd=np.clip(np.log1p(t-d)-bias[2],0,np.log1p(105))
    return tc,cap,np.maximum(-50,tc-np.expm1(logd))
def rh(t,d):
    return 100*np.exp(17.625*d/(243.04+d)-17.625*t/(243.04+t))
def fit(err,days,hrs,mask,h):
    if np.count_nonzero(mask)<100 or len(np.unique(days[mask]))<15:return None
    sel=mask&(hrs==h);active=len(np.unique(days[sel]))>=10
    return err[sel if active else mask].mean(axis=0),active
def replay(rows):
    if not rows:return []
    i=np.array([int(x[0].timestamp()) for x in rows]);v=np.array([int(x[1].timestamp()) for x in rows])
    ot=np.array([x[2] for x in rows]);od=np.array([x[3] for x in rows]);t=np.stack([x[4] for x in rows]);d=np.stack([x[5] for x in rows])
    days=(v+28800)//86400;hrs=((v+28800)//3600)%24
    err=np.stack((t-ot[:,None],d-od[:,None],np.log1p(t-d)-np.log1p(ot-od)[:,None]),axis=1)
    result=[]
    for init in np.unique(i):
        # use the same evaluation start for all windows, all members; 60d may have a shorter available history
        if init<datetime(2026,6,15,tzinfo=UTC).timestamp():continue
        idx=np.where(i==init)[0];cutoff=init-3600
        for h in np.unique(hrs[idx]):
            q=idx[hrs[idx]==h];fits={}
            for window in WINDOWS:
                mask=(i<init)&(v<=cutoff)&(v>cutoff-window*86400)
                f=fit(err,days,hrs,mask,h)
                if f is not None:fits[window]=f
            if len(fits)!=len(WINDOWS):continue
            for j in q:
                methods={"raw":(t[j],d[j])}
                active={}
                for window,(bias,a) in fits.items():
                    tc,cap,log=pred(t[j],d[j],bias)
                    methods[f"cap{window}"]=(tc,cap);methods[f"log{window}"]=(tc,log);active[str(window)]=a
                result.append((rows[j][1],ot[j],od[j],rows[j][6],methods,active))
    return result
def summary(rows,member,intervals=False,wet=False):
    days=len({local_day(x[0]) for x in rows})
    unique=len({x[0] for x in rows})
    if len(rows)<100 or days<15 or (wet and unique<20):return {"status":"insufficient_support"}
    times=[x[0] for x in rows];scores={};losses={}
    y=np.array([x[1] for x in rows]);z=np.array([x[2] for x in rows]);yr=rh(y,z)
    for k in ("raw",*(f"{m}{w}" for w in WINDOWS for m in ("cap","log"))):
        T=np.array([x[4][k][0][member] for x in rows]);D=np.array([x[4][k][1][member] for x in rows])
        a=np.abs(T-y);b=np.abs(D-z);c=np.abs(rh(T,D)-yr)
        scores[k]={"T_mae":float(a.mean()),"Td_mae":float(b.mean()),"derived_RH_mae_pp":float(c.mean()),"violations":int((D>T).sum())}
        losses[k]=(a,b,c)
    out={"status":"development_only","n":len(rows),"days":days,"unique_valid_hours":unique,"scores":scores,"active":{str(w):sum(x[5][str(w)] for x in rows) for w in WINDOWS}}
    if intervals:
        comparisons=(("cap30","log30"),("cap30","cap14"),("cap30","cap60"),("log30","log14"),("log30","log60"))
        out["paired_14d"]={a+"_minus_"+b:{k:paired_interval(list(zip(times,(losses[a][j]-losses[b][j]).tolist()))) for j,k in enumerate(("T","Td","derived_RH"))} for a,b in comparisons}
    return out
def execute(w):
    data,inventory=load(w)
    rows={k:replay(v) for k,v in data.items()}
    allrows=[x for v in rows.values() for x in v]
    if not allrows:raise ValueError("no common evaluations")
    wet=[x for x in allrows if x[3] is not None and x[3]>=1.5]
    other=[x for x in allrows if x[3] is not None and 0<=x[3]<1.5]
    return dict(schema="wawp-joint-robustness-development-v1",historical_receipt_verified=False,inventory=inventory,
        evaluation_start_init="2026-06-15",all_members={m:summary(allrows,j,m=="FAMILY_EQUAL") for j,m in enumerate(MEMBERS)},
        wet_members={m:summary(wet,j,m=="FAMILY_EQUAL",True) for j,m in enumerate(MEMBERS)},
        non_event_family=summary(other,len(MEMBERS)-1,True),
        lead_family={k:summary(v,len(MEMBERS)-1,True) for k,v in rows.items()},
        notes=["Shared seven-feed complete-case joint rows; same rows and dates for all windows; 60d trailing maximum, not necessarily 60 complete days","Positive paired gain favors second method; derived RH not observed sensor RH","Wet labels used for scoring only; no selection or production promotion"])
