"""Research-only wind, 6h rainfall and temperature uncertainty from shared archives.
No native-time assumption for provider returned hourly precipitation.
No individual observations, predictions, fit objects or timestamps are exported.
"""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime,timedelta,timezone
import math
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from src.retrospective_calibration import CORE,WEIGHTS,LEADS,pair_matrix
from src.retrospective_verification import load_runs,observation_at,forecast_value
from src.retrospective_observations import read_extended_obs
from scripts.research_astra_joint_replay import paired_interval,local_day
UTC=timezone.utc
START=datetime(2026,6,15,tzinfo=UTC)
RAIN_THRESHOLD=1.
def vector(speed,direction):
    if speed is None:return None
    if speed==0:return np.array([0.,0.])
    if direction is None:return None
    rad=math.radians(direction)
    return np.array([-speed*math.sin(rad),-speed*math.cos(rad)])
def direction(v):
    return np.degrees(np.arctan2(-v[...,0],-v[...,1]))%360
def angular(a,b):return np.abs((a-b+180)%360-180)
def eligible(mask,day,min_days=15,min_n=100):
    return mask.sum()>=min_n and len(np.unique(day[mask]))>=min_days
def clock(rows):
    i=np.array([int(r[0].timestamp()) for r in rows]);v=np.array([int(r[1].timestamp()) for r in rows])
    return i,v,(v+28800)//86400,((v+28800)//3600)%24
def slices(rows,window=30):
    i,v,d,h=clock(rows)
    for init in np.unique(i):
        if init<START.timestamp():continue
        cutoff=init-3600
        train=(i<init)&(v<=cutoff)&(v>cutoff-window*86400)
        if not eligible(train,d):continue
        ix=np.flatnonzero(i==init)
        for hour in np.unique(h[ix]):
            q=ix[h[ix]==hour];cell=train&(h==hour)
            active=eligible(cell,d,10,10)
            yield train,cell if active else train,q,active
def prepare(w):
    obs,provenance=read_extended_obs(w/"drive",w/"checkpoint.db.zst")
    runs,planned,conflicts,bundles=load_runs(w/"historical",min(obs),max(obs))
    wind={};rain={};temp={}
    for band,(lo,hi) in LEADS.items():
        wr=[]
        for init in sorted({t for _,t in planned}):
            payload=[runs.get((m,init),(None,None))[1] for m in CORE]
            if any(x is None for x in payload):continue
            for lead in range(lo,hi+1):
                v=init+timedelta(hours=lead)
                y=vector(observation_at(obs,v,"wind_speed_10m"),observation_at(obs,v,"wind_direction_10m"))
                x=[vector(forecast_value(p,lead,"wind_speed_10m"),forecast_value(p,lead,"wind_direction_10m")) for p in payload]
                if y is not None and all(z is not None for z in x):wr.append((init,v,y,np.stack(x)))
        wind[band]=wr
        raw=pair_matrix(runs,planned,obs,"precipitation",lo,hi)
        lookup={(i,v):(y,np.asarray(x[:-1],float)) for i,v,y,x in raw}
        rr=[]
        for i,v,y,x in raw:
            if v.hour%6 or v.minute:continue
            z=[lookup.get((i,v-timedelta(hours=j))) for j in range(6)]
            if any(t is None for t in z):continue
            rr.append((i,v,sum(t[0] for t in z),np.sum([t[1] for t in z],axis=0)))
        rain[band]=rr
        temp[band]=[(i,v,y,np.asarray(x[:-1],float)) for i,v,y,x in pair_matrix(runs,planned,obs,"temperature_2m",lo,hi)]
    return dict(wind=wind,rain=rain,ensemble=temp),dict(verified_bundles=bundles,accepted=len(runs),planned=len(planned),conflicts=len(conflicts),observation_provenance=provenance)
def common_support(rows):
    return len(rows)>=100 and len({local_day(r[0]) for r in rows})>=15
def counts(rows):
    return dict(n=len(rows),days=len({local_day(r[0]) for r in rows}),unique_valid_hours=len({r[0] for r in rows}))
def ci(rows,delta):return paired_interval([(r[0],float(d)) for r,d in zip(rows,delta)])
def wind_replay(rows):
    if not rows:return []
    y=np.stack([r[2] for r in rows]);x=np.stack([r[3] for r in rows])
    f=np.einsum("m,nmk->nk",WEIGHTS,x);err=f-y;out=[]
    for train,cell,ix,active in slices(rows):
        global_bias=err[train].mean(axis=0);local_bias=err[cell].mean(axis=0)
        nd=len({local_day(rows[j][1]) for j in np.flatnonzero(cell)})
        alpha=nd/(nd+15) if active else 0.
        for j in ix:
            p={"raw_vector":f[j],"global30_vector":f[j]-global_bias,
                "hour30_vector":f[j]-local_bias,"shrunk_hour30_vector":f[j]-(alpha*local_bias+(1-alpha)*global_bias)}
            # Do not clip vectors component-wise; reject all candidates together if implausible.
            if any(np.linalg.norm(z)>150 for z in p.values()):continue
            out.append((rows[j][1],y[j],p,float(np.dot(WEIGHTS,np.linalg.norm(x[j],axis=1))),active))
    return out
def wind_summary(rows):
    if not common_support(rows):return {"status":"insufficient_support"}
    y=np.stack([r[1] for r in rows]);ys=np.linalg.norm(y,axis=1)
    p={k:np.stack([r[2][k] for r in rows]) for k in rows[0][2]}
    speeds={k:np.linalg.norm(v,axis=1) for k,v in p.items()}
    # Direction error only on common non-calm >=2 kt rows, report excluded count.
    m=(ys>=2)&np.logical_and.reduce([s>=2 for s in speeds.values()])
    ds=int(m.sum());direction_days=len({local_day(r[0]) for r,z in zip(rows,m) if z})
    base=np.linalg.norm(p["raw_vector"]-y,axis=1);scores={}
    for k,v in p.items():
        loss=np.linalg.norm(v-y,axis=1);s=speeds[k]
        scores[k]=dict(vector_mae_kt=float(loss.mean()),speed_mae_kt=float(np.abs(s-ys).mean()),
                       direction_mae_deg=float(angular(direction(v[m]),direction(y[m])).mean()) if ds>=100 and direction_days>=15 else None,
                       calm_lt2_fraction=float((s<2).mean()),vector_gain_14d=ci(rows,base-loss) if k!="raw_vector" else None)
    return dict(status="provisional_wind_reference",**counts(rows),active_hour_pairs=sum(r[4] for r in rows),
                direction_common_pairs=ds,direction_common_days=direction_days,obs_calm_lt2_fraction=float((ys<2).mean()),
                scalar_raw_speed_mae_kt=float(np.abs(np.array([r[3] for r in rows])-ys).mean()),scores=scores)
def wind_execute(data):
    z={k:wind_replay(v) for k,v in data.items()};allrows=[r for v in z.values() for r in v]
    return dict(schema="wawp-wind-vector-development-v1",all=wind_summary(allrows),by_lead={k:wind_summary(v) for k,v in z.items()},
                notes=["Wind direction reference and model vs AWOS averaging are unverified; provisional comparison only","No gust or runway-component verification","Raw vector magnitude differs from scalar mean speed; common direction >=2 kt"])
def rain_features(x):
    vote=(x>=RAIN_THRESHOLD)@WEIGHTS;mean=x@WEIGHTS
    spread=np.sqrt(((x-mean[:,None])**2)@WEIGHTS)
    return vote,mean,np.column_stack((vote,np.log1p(mean),np.log1p(spread)))
def rain_replay(rows):
    if not rows:return [],{"fit_fail_groups":0}
    y=np.array([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);event=y>=RAIN_THRESHOLD
    vote,mean,f=rain_features(x);_,_,day,_=clock(rows)
    out=[];failed=0
    for train,cell,ix,active in slices(rows,60):
        # Use same lead-band training across UTC block ends; positive support in unique hours/dates.
        wet=train&event;dry=train&~event
        if wet.sum()<20 or dry.sum()<20 or len(np.unique(day[wet]))<10 or len({rows[j][1] for j in np.flatnonzero(wet)})<20:
            failed+=1;continue
        clim=(wet.sum()+.5)/(train.sum()+1)
        model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=20261213))
        model.fit(f[train],event[train]);pr=model.predict_proba(f[ix])[:,1]
        # Expected total amount includes sub-threshold rain, never treats event probability as mm.
        aw=float(y[wet].mean());ad=float(y[dry].mean())
        # Mean scaling is bounded and fitted on all past observations including zero.
        scale=float(np.clip(y[train].sum()/max(mean[train].sum(),1e-6),.25,4))
        for j,p in zip(ix,pr):
            prob={"raw_vote":float(vote[j]),"climatology":float(clim),"mos":float(p)}
            amt={"raw_mean":float(mean[j]),"mean_scaled":float(mean[j]*scale),"climatological_amount":float(y[train].mean()),"hurdle_mos":float(p*aw+(1-p)*ad)}
            out.append((rows[j][1],float(y[j]),prob,amt))
    return out,{"fit_fail_groups":failed}
def rain_summary(rows):
    if not common_support(rows):return {"status":"insufficient_support"}
    y=np.array([r[1] for r in rows]);e=y>=RAIN_THRESHOLD
    event_dates=len({local_day(r[0]) for r,v in zip(rows,e) if v});wet_hours=len({r[0] for r,v in zip(rows,e) if v})
    if min(e.sum(),(~e).sum())<20 or event_dates<15 or wet_hours<20:return {"status":"insufficient_event_support"}
    from sklearn.metrics import average_precision_score,roc_auc_score
    base=(np.array([r[2]["raw_vote"] for r in rows])-e)**2;probs={};amount={}
    for k in rows[0][2]:
        p=np.array([r[2][k] for r in rows]);loss=(p-e)**2
        probs[k]=dict(brier=float(loss.mean()),ap=float(average_precision_score(e,p)),auc=float(roc_auc_score(e,p)),mean_probability=float(p.mean()),brier_gain_14d=ci(rows,base-loss) if k!="raw_vote" else None)
    base=np.abs(np.array([r[3]["raw_mean"] for r in rows])-y)
    for k in rows[0][3]:
        a=np.array([r[3][k] for r in rows]);loss=np.abs(a-y)
        amount[k]=dict(mae_mm=float(loss.mean()),rmse_mm=float(np.sqrt(np.mean((a-y)**2))),bias_mm=float((a-y).mean()),mae_gain_14d=ci(rows,base-loss) if k!="raw_mean" else None)
    return dict(status="development_only",**counts(rows),event_pairs=int(e.sum()),event_days=event_dates,unique_wet_ends=wet_hours,prevalence=float(e.mean()),probability=probs,amount=amount)
def rain_execute(data):
    z={k:rain_replay(v) for k,v in data.items()}
    return dict(schema="wawp-six-hour-rain-development-v1",threshold_mm=RAIN_THRESHOLD,interval_hours=6,all=rain_summary([r for v,q in z.values() for r in v]),
                by_lead={k:rain_summary(v) for k,(v,q) in z.items()},fit_attrition={k:q for k,(v,q) in z.items()},
                notes=["Complete UTC-aligned 6h sums of provider-returned hourly fields, not verified native accumulations","Direct archived hourly observation totals; no interpolation or missing-as-zero","60d trailing max, event support gates; no official threshold or probability calibration promotion"])
def weighted_quantile(x,w,q):
    ix=np.argsort(x);return float(x[ix][min(np.searchsorted(np.cumsum(w[ix]),q),len(x)-1)])
def interval_score(y,lo,hi,alpha):
    return (hi-lo)+2/alpha*max(lo-y,0)+2/alpha*max(y-hi,0)
def ensemble_replay(rows):
    if not rows:return []
    y=np.array([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);mean=x@WEIGHTS
    error=mean-y;out=[]
    for train,cell,ix,active in slices(rows):
        # Family-aware weighting, 50% shrinkage to fixed family-equal weights.
        mae=np.mean(np.abs(x[train]-y[train,None]),axis=0)
        w=WEIGHTS/np.maximum(mae,.25);w=w/w.sum();w=.5*w+.5*WEIGHTS
        bias=float(error[cell].mean());res=-error[cell]+bias
        q10,q90=np.quantile(res,[.1,.9])
        for j in ix:
            raw=(weighted_quantile(x[j],WEIGHTS,.1),weighted_quantile(x[j],WEIGHTS,.9))
            center=float(mean[j]-bias)
            out.append((rows[j][1],float(y[j]),{"family_equal":float(mean[j]),"hour30":center,"shrunk_inverse_mae":float(x[j]@w)},
                        {"raw_member_80":raw,"residual80":(center+float(q10),center+float(q90))},active))
    return out
def ensemble_summary(rows):
    if not common_support(rows):return {"status":"insufficient_support"}
    y=np.array([r[1] for r in rows]);p={};q={};base=np.abs(np.array([r[2]["family_equal"] for r in rows])-y)
    for k in rows[0][2]:
        loss=np.abs(np.array([r[2][k] for r in rows])-y)
        p[k]=dict(mae=float(loss.mean()),mae_gain_14d=ci(rows,base-loss) if k!="family_equal" else None)
    raw=np.array([interval_score(r[1],*r[3]["raw_member_80"],.2) for r in rows])
    for k in rows[0][3]:
        lo=np.array([r[3][k][0] for r in rows]);hi=np.array([r[3][k][1] for r in rows])
        loss=np.array([interval_score(v,a,b,.2) for v,a,b in zip(y,lo,hi)])
        q[k]=dict(coverage=float(((y>=lo)&(y<=hi)).mean()),mean_width_c=float((hi-lo).mean()),interval_score=float(loss.mean()),score_gain_14d=ci(rows,raw-loss) if k!="raw_member_80" else None)
    return dict(status="development_only",**counts(rows),active_hour_pairs=sum(r[4] for r in rows),point=p,intervals=q)
def ensemble_execute(data):
    z={k:ensemble_replay(v) for k,v in data.items()}
    return dict(schema="wawp-temperature-ensemble-development-v1",all=ensemble_summary([r for v in z.values() for r in v]),by_lead={k:ensemble_summary(v) for k,v in z.items()},
                notes=["Raw central member interval is not a calibrated ensemble probability","Residual interval 80% target; same sample and past-only fit","Shrunk inverse-MAE weights fixed recipe, no operational change"])
def execute(w):
    data,inventory=prepare(w)
    fns={"wind":wind_execute,"rain":rain_execute,"ensemble":ensemble_execute}
    results={};failed=[]
    with ProcessPoolExecutor(max_workers=3) as ex:
        jobs={ex.submit(fns[k],v):k for k,v in data.items()}
        for f in as_completed(jobs):
            k=jobs[f]
            try:results[k]=f.result();print("PASS "+k,flush=True)
            except Exception:failed.append(k);print("FAIL "+k,flush=True)
    return dict(schema="wawp-parallel-variable-development-v1",historical_receipt_verified=False,inventory=inventory,results=results,failed_tracks=failed,locked_atmospheric_pairs_accessed=0)
