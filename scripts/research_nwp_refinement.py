"""Fixed exploratory refinement of rainfall, wind and temperature uncertainty.
One read-only archive acquisition; aggregate-only outputs, no fitted objects.
"""
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import datetime,timedelta,timezone
import numpy as np
from scripts import research_nwp_variable_calibration as old
from src.retrospective_verification import load_runs,observation_at,forecast_value
from src.retrospective_observations import read_extended_obs
UTC=timezone.utc
START=old.START
CORE=old.CORE
COHORTS={"seven":tuple(CORE),"gfs_icon":("GFS_GLOBAL","ICON_SEAMLESS"),"gfs":("GFS_GLOBAL",)}
BANDS={"12-48":(12,48),"49-96":(49,96)}
THRESHOLD=1.
def weights(models):
    w=np.array([.5 if m in ("ECMWF_HRES","ECMWF_IFS_9KM") and all(a in models for a in ("ECMWF_HRES","ECMWF_IFS_9KM")) else 1. for m in models])
    return w/w.sum()
def support(rows):
    # counts are aggregate only; distinct observed ends and dates, not storm identities
    wet=[r for r in rows if r[2]>=THRESHOLD]
    return dict(pairs=len(rows),unique_ends=len({r[1] for r in rows}),dates=len({old.local_day(r[1]) for r in rows}),
                wet_pairs=len(wet),dry_pairs=len(rows)-len(wet),wet_unique_ends=len({r[1] for r in wet}),wet_dates=len({old.local_day(r[1]) for r in wet}))
def reason(q,train=True):
    keys=[]
    if q["pairs"]<100:keys.append("pairs_lt100")
    if q["dates"]<15:keys.append("dates_lt15")
    if q["wet_pairs"]<20:keys.append("wet_pairs_lt20")
    if q["dry_pairs"]<20:keys.append("dry_pairs_lt20")
    if q["wet_dates"]<(10 if train else 15):keys.append("wet_dates")
    if q["wet_unique_ends"]<20:keys.append("wet_unique_ends_lt20")
    return keys
def amounts(init,end,payload,obs,minimum_lead=1):
    lead=int((end-init).total_seconds()/3600)
    if lead-5<minimum_lead:return None,None
    y=[observation_at(obs,end-timedelta(hours=j),"precipitation") for j in range(6)]
    x=[forecast_value(payload,lead-j,"precipitation") for j in range(6)] if payload is not None else [None]*6
    return (sum(y) if None not in y else None,sum(x) if None not in x else None)
def rain_rows(runs,planned,obs,models,lo,hi,legacy=False):
    rows=[];q=Counter();init_set=sorted({i for _,i in planned})
    # Denominator is elapsed target ends within the observed archive range, not future horizons.
    begin,end=min(obs),max(obs)
    for i in init_set:
        payload=[runs.get((m,i),(None,None))[1] for m in models]
        for lead in range(lo,hi+1):
            v=i+timedelta(hours=lead)
            if v.hour%6 or not begin<=v<=end:continue
            q["planned_ends"]+=1
            if lead-5<(lo if legacy else 1):q["band_boundary_loss"]+=1;continue
            if any(p is None for p in payload):q["missing_model_cycle"]+=1;continue
            ys=[];xs=[]
            for p in payload:
                y,x=amounts(i,v,p,obs,lo if legacy else 1);ys.append(y);xs.append(x)
            if None in ys:q["missing_observed_hour"]+=1;continue
            if None in xs:q["missing_forecast_hour"]+=1;continue
            q["complete"]+=1
            rows.append((i,v,ys[0],np.array(xs,float)))
    if q["planned_ends"]!=sum(q[k] for k in ("band_boundary_loss","missing_model_cycle","missing_observed_hour","missing_forecast_hour","complete")):raise ValueError("partition")
    return rows,dict(q)
def train_mask(rows,init,days):
    cut=init-timedelta(hours=1)
    return [r for r in rows if r[0]<init and cut-timedelta(days=days)<r[1]<=cut]
def legacy_audit(rows):
    counts=Counter();eligible_rows=[]
    for i in sorted({r[0] for r in rows if r[0]>=START}):
        past=train_mask(rows,i,60);s=support(past)
        current=[r for r in rows if r[0]==i];groups=len({r[1].hour for r in current})
        counts["evaluated_groups"]+=groups
        if s["pairs"]<100 or s["dates"]<15:
            counts["prior_outer_gate_not_counted"]+=groups
            for k in reason(s):
                if k in ("pairs_lt100","dates_lt15"):counts[k]+=groups
            continue
        bad=reason(s)
        if bad:
            counts["legacy_reported_fail_groups"]+=groups
            for k in bad:counts[k]+=groups
        else:
            counts["fit_eligible_groups"]+=groups
            eligible_rows.extend(current)
    return dict(groups=dict(counts),raw_support=support(rows),eligible_evaluation_support=support(eligible_rows),
                verification_reasons=reason(support(eligible_rows),False))
def features(rows,w):
    x=np.stack([r[3] for r in rows]);mean=x@w
    vote=(x>=THRESHOLD)@w;spread=np.sqrt(((x-mean[:,None])**2)@w)
    lead=np.array([(r[1]-r[0]).total_seconds()/3600 for r in rows])/24
    hour=np.array([(r[1].hour+8)%24 for r in rows])*np.pi/12
    return vote,mean,np.column_stack((vote,np.log1p(mean),np.log1p(spread),lead,np.sin(hour),np.cos(hour)))
def fit_rain(past,now,w):
    y=np.array([r[2] for r in past]);event=y>=THRESHOLD
    vote,m,f=features(past,w);q,mean,x=features(now,w)
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=20261213))
    model.fit(f,event);p=model.predict_proba(x)[:,1]
    clim=(event.sum()+.5)/(len(y)+1)
    a,b=y[event].mean(),y[~event].mean()
    factor=np.clip(y.sum()/max(m.sum(),1e-6),.25,4.)
    return [(r[0],r[1],r[2],{"raw_vote":float(q[j]),"climatology":float(clim),"mos":float(p[j])},
             {"raw_mean":float(mean[j]),"climatological_amount":float(y.mean()),"mean_scaled":float(mean[j]*factor),"hurdle_mos":float(p[j]*a+(1-p[j])*b)}) for j,r in enumerate(now)]
def rain_scores(rows):
    simple=[(r[0],r[1],r[2],None) for r in rows];s=support(simple)
    bad=reason(s,False)
    if bad:return dict(status="insufficient_support",support=s,reasons=bad)
    # use existing scores but use full init/valid identity internally for comparisons
    return dict(support=s,metrics=old.rain_summary([(r[1],r[2],r[3],r[4]) for r in rows]))
def rain_fit(rows,w):
    out={60:[],120:[]};diagnostics={}
    for days in (60,120):
        c=Counter()
        for init in sorted({r[0] for r in rows if r[0]>=START}):
            past=train_mask(rows,init,days);now=[r for r in rows if r[0]==init]
            bad=reason(support(past));c["planned_init_groups"]+=1
            if bad:
                c["rejected_init_groups"]+=1
                for k in bad:c[k]+=1
                continue
            c["accepted_init_groups"]+=1
            out[days].extend(fit_rain(past,now,w))
        diagnostics[str(days)]=dict(c)
    ids=set((r[0],r[1]) for r in out[60])&set((r[0],r[1]) for r in out[120])
    return dict(training_rejections=diagnostics,available={str(k):rain_scores(v) for k,v in out.items()},
                common_window={str(k):rain_scores([r for r in v if (r[0],r[1]) in ids]) for k,v in out.items()}),out[120]
def rainfall(data):
    rows,legacy=data;output={};pred={}
    for cohort,bands in rows.items():
        output[cohort]={};pred[cohort]={}
        for band,(r,q) in bands.items():
            result,p=rain_fit(r,weights(COHORTS[cohort]));output[cohort][band]=dict(attrition=q,source_support=support(r),**result);pred[cohort][band]=p
    common={}
    for band in BANDS:
        ids=set.intersection(*[set((r[0],r[1]) for r in pred[k][band]) for k in COHORTS])
        common[band]={k:rain_scores([r for r in pred[k][band] if (r[0],r[1]) in ids]) for k in COHORTS}
    return dict(schema="wawp-rain-attrition-v2",legacy={k:dict(attrition=q,**legacy_audit(r)) for k,(r,q) in legacy.items()},
        cohorts=output,common_cohort_120d=common,notes=["Sequential mutually exclusive archive attrition; training rejection reasons can overlap","Six-hour block ending lead defines band; complete interval may begin before band boundary, never before initialization","120d trailing maximum, not guaranteed 120 days history; identical support gates, pooled lead bands fixed before analysis","Provider-returned sums not verified native; no cross-cohort rankings on unequal samples; no independent storm counts"])
def map_speed(raw,train_x,train_y):
    # Deterministic empirical quantile mapping, tie midpoint, no extrapolated negative speeds.
    p=(np.searchsorted(np.sort(train_x),raw,"left")+np.searchsorted(np.sort(train_x),raw,"right"))/(2*len(train_x))
    return float(np.quantile(train_y,p))
def rescale(v,raw,speed):
    n=np.linalg.norm(v)
    if n<1e-9:v=raw;n=np.linalg.norm(v)
    if n<1e-9:return np.zeros(2) if speed<1e-9 else None
    return v*speed/n
def wind_rows(rows):
    if not rows:return []
    y=np.stack([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);f=np.einsum("m,nmk->nk",old.WEIGHTS,x)
    raw_speed=np.linalg.norm(x,axis=2)@old.WEIGHTS;ys=np.linalg.norm(y,axis=1);err=f-y;out=[]
    for train,cell,ix,active in old.slices(rows):
        b=err[cell].mean(axis=0)
        for j in ix:
            v=f[j]-b
            speed=max(0.,float(raw_speed[j]-(raw_speed[cell]-ys[cell]).mean()))
            q=map_speed(raw_speed[j],raw_speed[cell],ys[cell])
            p={"raw_vector":f[j],"hour30_vector":v,"scalar_bias_direction":rescale(v,f[j],speed),
               "scalar_qm_direction":rescale(v,f[j],q)}
            if any(z is None or np.linalg.norm(z)>150 for z in p.values()):continue
            out.append((rows[j][1],y[j],p,float(raw_speed[j]),active))
    return out
def wind_summary(rows):
    z=old.wind_summary(rows)
    if "scores" not in z:return z
    y=np.array([np.linalg.norm(r[1])<2 for r in rows])
    for k,p in z["scores"].items():
        s=np.array([np.linalg.norm(r[2][k]) for r in rows]);a=s<2
        hits=int((a&y).sum());false=int((a&~y).sum());miss=int((~a&y).sum())
        p.update(lowwind_frequency_bias_pp=100*float(a.mean()-y.mean()),lowwind_binary_brier=float(np.mean(a!=y)),
                 lowwind_pod=hits/(hits+miss) if hits+miss else None,lowwind_far=false/(hits+false) if hits+false else None,
                 speed_q90=float(np.quantile(s,.9)))
    z["observed_speed_q90"]=float(np.quantile([np.linalg.norm(r[1]) for r in rows],.9))
    return z
def wind(data):
    z={k:wind_rows(v) for k,v in data.items()}
    return dict(schema="wawp-wind-distribution-v2",all=wind_summary([r for v in z.values() for r in v]),by_lead={k:wind_summary(v) for k,v in z.items()},
                notes=["Magnitude corrected separately then reconstructed using corrected vector direction; common valid cases only","Low-wind event <2kt, not official calm definition; reference and averaging unverified"])
def uncertainty_rows(rows):
    if not rows:return []
    i,v,d,h=old.clock(rows);y=np.array([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);mean=x@old.WEIGHTS;err=mean-y
    history=[];out=[]
    for init in np.unique(i):
        cut=init-3600;train=(i<init)&(v<=cut)&(v>cut-30*86400)
        if not old.eligible(train,d):continue
        mae=np.mean(np.abs(x[train]-y[train,None]),axis=0)
        w=old.WEIGHTS/np.maximum(mae,.25);w=.5*w/w.sum()+.5*old.WEIGHTS
        ix=np.flatnonzero(i==init)
        for hour in np.unique(h[ix]):
            cell=train&(h==hour)
            if not old.eligible(cell,d,10,10):cell=train
            bias=float(err[cell].mean());wbias=float((x[cell]@w-y[cell]).mean())
            insample=-err[cell]+bias;q10,q90=np.quantile(insample,[.1,.9])
            q=ix[h[ix]==hour]
            # Only prior forecast errors with mature outcomes. Current-init predictions
            # are appended after querying and cannot enter the current fit.
            past=[z for z in history if z[0]<init and cut-60*86400<z[1]<=cut]
            use=past
            loc=[z for z in past if ((z[1]+28800)//3600)%24==hour]
            if len({z[1] for z in loc})>=40 and len({(z[1]+28800)//86400 for z in loc})>=10:use=loc
            mature=len({z[1] for z in use})>=100 and len({(z[1]+28800)//86400 for z in use})>=15
            if mature:
                residual=np.array([z[2] for z in use]);l,u=np.quantile(residual,[.1,.9]);s=float(np.quantile(np.abs(residual),.8))
            for j in q:
                center=float(mean[j]-bias);weighted=float(x[j]@w-wbias)
                if init>=START.timestamp() and mature:
                    raw=(old.weighted_quantile(x[j],old.WEIGHTS,.1),old.weighted_quantile(x[j],old.WEIGHTS,.9))
                    out.append((rows[j][1],float(y[j]),{"family_equal":float(mean[j]),"hour30":center,"weighted_hour30":weighted},
                                {"raw_member_80":raw,"residual80":(center+float(q10),center+float(q90)),
                                 "prequential_asymmetric80":(center+float(l),center+float(u)),"prequential_symmetric80":(center-s,center+s)},True))
                history.append((init,v[j],float(y[j]-center)))
    return out
def uncertainty(data):
    z={k:uncertainty_rows(v) for k,v in data.items()}
    return dict(schema="wawp-temperature-uncertainty-v2",all=old.ensemble_summary([r for v in z.values() for r in v]),by_lead={k:old.ensemble_summary(v) for k,v in z.items()},
                notes=["Historical prequential residuals from forecasts fit on earlier outcomes, not in-sample residuals","60d residual trailing maximum; common mature cohort; no independent coverage guarantee or production promotion"])
def execute(w):
    data,inventory=old.prepare(w)
    obs,_=read_extended_obs(w/"drive",w/"checkpoint.db.zst")
    runs,planned,_,_=load_runs(w/"historical",min(obs),max(obs))
    rain={k:{band:rain_rows(runs,planned,obs,m,*limits) for band,limits in BANDS.items()} for k,m in COHORTS.items()}
    legacy={k:rain_rows(runs,planned,obs,CORE,*limits,legacy=True) for k,limits in old.LEADS.items()}
    tasks={"wind":(wind,data["wind"]),"rain":(rainfall,(rain,legacy)),"uncertainty":(uncertainty,data["ensemble"])}
    results={};failed=[]
    with ProcessPoolExecutor(max_workers=3) as ex:
        jobs={ex.submit(fn,d):k for k,(fn,d) in tasks.items()}
        for f in as_completed(jobs):
            k=jobs[f]
            try:results[k]=f.result();print("PASS "+k,flush=True)
            except Exception:failed.append(k);print("FAIL "+k,flush=True)
    return dict(schema="wawp-nwp-refinement-v1",inventory=inventory,historical_receipt_verified=False,results=results,failed_tracks=failed,locked_atmospheric_pairs_accessed=0)
