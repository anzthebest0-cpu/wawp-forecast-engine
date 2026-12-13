"""Development-only followup: honest fallback, wind occurrence, mature residuals."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
from datetime import timedelta
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import average_precision_score,roc_auc_score
from scripts import research_nwp_refinement as ref
from scripts import research_nwp_variable_calibration as old
from src.retrospective_observations import read_extended_obs
from src.retrospective_verification import load_runs
def rain_policy(rows,w):
    out=[];diag=Counter()
    for init in sorted({r[0] for r in rows if r[0]>=old.START}):
        cut=init-timedelta(hours=1)
        past=[r for r in rows if r[0]<init and r[1]<=cut]
        now=[r for r in rows if r[0]==init]
        bad=ref.reason(ref.support(past))
        if not bad:
            p=ref.fit_rain(past,now,w);mode="fitted"
        else:
            mode="raw_fallback"
            for k in bad:diag[k]+=1
            vote,mean,_=ref.features(now,w)
            # All policies evaluated on identical rows, including no-fit periods.
            p=[(r[0],r[1],r[2],{"raw_vote":float(vote[j]),"mos":float(vote[j])},{"raw_mean":float(mean[j]),"hurdle_mos":float(mean[j])}) for j,r in enumerate(now)]
        diag[mode+"_groups"]+=1;diag[mode+"_pairs"]+=len(now)
        diag[mode+"_wet_pairs"]+=sum(r[2]>=ref.THRESHOLD for r in now)
        for i,v,y,probs,amount in p:
            clim=(sum(r[2]>=ref.THRESHOLD for r in past)+.5)/(len(past)+1) if past else probs["raw_vote"]
            ca=float(np.mean([r[2] for r in past])) if past else amount["raw_mean"]
            out.append((i,v,y,{"raw_vote":probs["raw_vote"],"climatology_or_raw":float(clim),"expanding_mos_or_raw":probs["mos"]},
                        {"raw_mean":amount["raw_mean"],"climatology_or_raw":ca,"expanding_hurdle_or_raw":amount["hurdle_mos"]}))
    return out,dict(diag)
def rain(data):
    pred={};report={}
    for c,bands in data.items():
        pred[c]={};report[c]={}
        for band,(rows,attr) in bands.items():
            p,d=rain_policy(rows,ref.weights(ref.COHORTS[c]));pred[c][band]=p
            report[c][band]={"attrition":attr,"policy_counts":d,"full_available":ref.rain_scores(p)}
    common={}
    for band in ref.BANDS:
        keys=set.intersection(*[{(r[0],r[1]) for r in pred[c][band]} for c in ref.COHORTS])
        common[band]={c:ref.rain_scores([r for r in pred[c][band] if (r[0],r[1]) in keys]) for c in ref.COHORTS}
    return dict(schema="wawp-rain-expanding-policy-v1",cohorts=report,common=common,notes=["Fit on all earlier mature archive outcomes; raw fallback if original gates fail","All evaluable June15 onward targets included, not fit-success-selected","No independent storms or native interval claim; if evaluation support fails scores remain withheld"])
def wind_features(x,rows):
    scalar=np.linalg.norm(x,axis=2)@old.WEIGHTS
    f=np.einsum("m,nmk->nk",old.WEIGHTS,x);mag=np.linalg.norm(f,axis=1)
    vote=(np.linalg.norm(x,axis=2)<2)@old.WEIGHTS
    _,_,_,h=old.clock(rows);a=h*np.pi/12
    lead=np.array([(r[1]-r[0]).total_seconds()/86400 for r in rows])
    return scalar,f,vote,np.column_stack((scalar,mag,vote,np.sin(a),np.cos(a),lead))
def event_support(mask,event,dates):
    return min(int((mask&event).sum()),int((mask&~event).sum()))>=50 and min(len(np.unique(dates[mask&event])),len(np.unique(dates[mask&~event])))>=15
def wind_band(rows):
    if not rows:return [],{}
    y=np.stack([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);ys=np.linalg.norm(y,axis=1);event=ys<2
    scalar,f,vote,features=wind_features(x,rows);err=f-y;i,v,d,h=old.clock(rows);out=[];qc=Counter()
    for init in np.unique(i):
        if init<old.START.timestamp():continue
        ix=np.flatnonzero(i==init);qc["expected"]+=len(ix)
        cut=init-3600;train=(i<init)&(v<=cut)&(v>cut-30*86400)
        if not old.eligible(train,d) or not event_support(train,event,d):
            qc["fit_unavailable"]+=len(ix);continue
        m=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=20261213))
        m.fit(features[train],event[train]);pr=m.predict_proba(features[ix])[:,1]
        clim=float((event[train].sum()+.5)/(train.sum()+1))
        for j,p in zip(ix,pr):
            cell=train&(h==h[j])
            active=old.eligible(cell,d,10,10)
            if not active:cell=train
            vv=f[j]-err[cell].mean(axis=0)
            speed=max(0.,float(scalar[j]-(scalar[cell]-ys[cell]).mean()))
            # A distinct deterministic sensitivity, not an aviation decision threshold.
            guarded=min(speed,1.9) if p>=.5 else max(speed,2.)
            z={"raw_vector":f[j],"hour30_vector":vv,"scalar_bias_direction":ref.rescale(vv,f[j],speed),"event_guard_direction":ref.rescale(vv,f[j],guarded)}
            if any(a is None or np.linalg.norm(a)>150 for a in z.values()):qc["invalid_common_vector"]+=1;continue
            probs={"raw_member_vote":float(vote[j]),"climatology":clim,"logistic":float(p),
                   "scalar_binary":float(speed<2),"raw_vector_binary":float(np.linalg.norm(f[j])<2)}
            out.append(((rows[j][1],y[j],z,float(scalar[j]),active),probs))
    qc["complete"]=len(out);return out,dict(qc)
def wind_report(rows):
    z=ref.wind_summary([r[0] for r in rows])
    if "scores" not in z:return z
    y=np.array([np.linalg.norm(r[0][1])<2 for r in rows]);t=[r[0][0] for r in rows]
    if min(y.sum(),(~y).sum())<20:return z
    base=np.array([r[1]["raw_member_vote"] for r in rows]);loss=(base-y)**2
    z["probability"]={}
    for k in rows[0][1]:
        p=np.array([r[1][k] for r in rows]);z["probability"][k]=dict(brier=float(((p-y)**2).mean()),ap=float(average_precision_score(y,p)),auc=float(roc_auc_score(y,p)),mean_probability=float(p.mean()),gain_14d=old.paired_interval([(a,float(b)) for a,b in zip(t,loss-(p-y)**2)]) if k!="raw_member_vote" else None)
    return z
def wind(data):
    z={k:wind_band(v) for k,v in data.items()}
    return dict(schema="wawp-lowwind-occurrence-v1",all=wind_report([r for v,q in z.values() for r in v]),by_lead={k:wind_report(v) for k,(v,q) in z.items()},attrition={k:q for k,(v,q) in z.items()},notes=["<2kt research event, not official calm; probability separate from vector point forecast","Fixed .5 probability boundary sensitivity, no threshold selection or operational use","Wind reference/averaging not certified"])
def select_residuals(history,init,hour):
    cut=init-3600
    # One most recent prior prediction per valid hour, matured before cutoff.
    unique={}
    for a,v,e in history:
        if a<init and cut-60*86400<v<=cut and (v not in unique or a>unique[v][0]):unique[v]=(a,v,e)
    allrows=list(unique.values())
    def ok(z):return len(z)>=100 and len({(r[1]+28800)//86400 for r in z})>=15
    near=[r for r in allrows if abs((((r[1]+28800)//3600)%24-hour+12)%24-12)<=2]
    if not ok(allrows):return None,None,"unavailable"
    return allrows,near if ok(near) else allrows,"near_hour" if ok(near) else "global_fallback"
def unc_band(rows):
    if not rows:return [],{}
    i,v,d,h=old.clock(rows);y=np.array([r[2] for r in rows]);x=np.stack([r[3] for r in rows]);mean=x@old.WEIGHTS;err=mean-y
    hist=[];out=[];qc=Counter()
    for init in np.unique(i):
        ix=np.flatnonzero(i==init);evaluation=init>=old.START.timestamp()
        if evaluation:qc["expected"]+=len(ix)
        cut=init-3600;train=(i<init)&(v<=cut)&(v>cut-30*86400)
        if not old.eligible(train,d):
            if evaluation:qc["point_fit_unavailable"]+=len(ix)
            continue
        mae=np.mean(np.abs(x[train]-y[train,None]),axis=0);w=old.WEIGHTS/np.maximum(mae,.25);w=.5*w/w.sum()+.5*old.WEIGHTS
        pending=[]
        for hour in np.unique(h[ix]):
            q=ix[h[ix]==hour];cell=train&(h==hour)
            active=old.eligible(cell,d,10,10)
            if not active:cell=train
            bias=float(err[cell].mean());wbias=float((x[cell]@w-y[cell]).mean())
            q10,q90=np.quantile(-err[cell]+bias,[.1,.9])
            allres,near,mode=select_residuals(hist,init,hour)
            if evaluation:qc[mode]+=len(q)
            if allres is not None:
                a=np.array([z[2] for z in allres]);b=np.array([z[2] for z in near])
                gl,gu=np.quantile(a,[.1,.9]);nl,nu=np.quantile(b,[.1,.9]);s=float(np.quantile(np.abs(a),.8))
            for j in q:
                center=float(mean[j]-bias);weighted=float(x[j]@w-wbias)
                pending.append((init,v[j],float(y[j]-center)))
                if evaluation and allres is not None:
                    raw=(old.weighted_quantile(x[j],old.WEIGHTS,.1),old.weighted_quantile(x[j],old.WEIGHTS,.9))
                    out.append((rows[j][1],float(y[j]),{"family_equal":float(mean[j]),"hour30":center,"weighted_hour30":weighted},
                                {"raw_member_80":raw,"residual80":(center+float(q10),center+float(q90)),
                                 "prequential_global80":(center+float(gl),center+float(gu)),
                                 "prequential_nearhour80":(center+float(nl),center+float(nu)),
                                 "prequential_symmetric80":(center-s,center+s)},active))
        hist.extend(pending)
    qc["complete"]=len(out);return out,dict(qc)
def uncertainty(data):
    z={k:unc_band(v) for k,v in data.items()}
    return dict(schema="wawp-prequential-repaired-v1",all=old.ensemble_summary([r for v,q in z.values() for r in v]),by_lead={k:old.ensemble_summary(v) for k,(v,q) in z.items()},attrition={k:q for k,(v,q) in z.items()},notes=["100 distinct valid hours and 15 days for either pool; circular +/-2h near-hour pool else eligible global fallback","One mature most-recent residual per valid time in lead band; no same-init or future outcomes","Coverage target 80% not guaranteed; nominal retrospective intervals"])
def execute(w):
    data,inventory=old.prepare(w)
    obs,_=read_extended_obs(w/"drive",w/"checkpoint.db.zst")
    runs,planned,_,_=load_runs(w/"historical",min(obs),max(obs))
    rain_data={k:{b:ref.rain_rows(runs,planned,obs,m,*limits) for b,limits in ref.BANDS.items()} for k,m in ref.COHORTS.items()}
    tasks={"wind":(wind,data["wind"]),"rain":(rain,rain_data),"uncertainty":(uncertainty,data["ensemble"])}
    results={};failed=[]
    with ProcessPoolExecutor(max_workers=3) as ex:
        jobs={ex.submit(fn,d):k for k,(fn,d) in tasks.items()}
        for f in as_completed(jobs):
            k=jobs[f]
            try:results[k]=f.result();print("PASS "+k,flush=True)
            except Exception:failed.append(k);print("FAIL "+k,flush=True)
    return dict(schema="wawp-nwp-followup-v1",inventory=inventory,historical_receipt_verified=False,results=results,failed_tracks=failed,locked_atmospheric_pairs_accessed=0)
