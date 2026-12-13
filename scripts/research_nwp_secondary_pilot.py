"""Three isolated secondary rehearsals on entirely fabricated inputs."""
import hashlib,json,math,sqlite3,sys,tempfile
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import brier_score_loss
from scripts import research_nwp_secondary_ledger as led
from scripts import research_nwp_validation_ledger as core
from scripts import research_nwp_variable_calibration as old
from scripts.research_astra_robust_joint import pred,rh
from scripts.research_nwp_refinement import rescale
from scripts.research_nwp_followup import event_support,select_residuals
from scripts.research_nwp_excluded_pilot import START,DAYS,DAY,H,LEADS,stamp
def fixture(i,v):
    h=(v//H+8)%24;phase=2*np.pi*h/24
    t=28+2*np.sin(phase)+.4*np.sin(v/DAY/3)
    d=t-2-.4*np.cos(phase)
    # Artificial recurring low wind in both classes on each date.
    speed=1.4 if h<7 else 4.2+.6*np.sin(phase)
    angle=phase/2
    y=np.array([speed*np.cos(angle),speed*np.sin(angle)])
    j=np.arange(7);noise=.2*np.cos((i+v)/H/7+j)
    xt=t+1.1+.4*np.sin(phase)+.25*j+noise
    xd=d+.3+.12*j-noise
    xv=np.column_stack((y[0]+.8+.1*j+noise,y[1]-.4+.1*j-noise))
    return float(t),float(d),y,xt,xd,xv
def history():
    rows=[]
    for i in range(START-65*DAY,START+DAYS*DAY,12*H):
        for h in LEADS:
            v=i+h*H;rows.append((i,v,h,*fixture(i,v)))
    return rows
def prepared(track,rows):
    i=np.array([r[0] for r in rows]);v=np.array([r[1] for r in rows]);lead=np.array([r[2] for r in rows])
    d=(v+8*H)//DAY;h=((v+8*H)//H)%24
    y=np.array([r[3] for r in rows]);td=np.array([r[4] for r in rows]);yw=np.stack([r[5] for r in rows])
    xt=np.stack([r[6] for r in rows]);xd=np.stack([r[7] for r in rows]);xw=np.stack([r[8] for r in rows])
    t=xt@old.WEIGHTS;dew=xd@old.WEIGHTS;f=np.einsum("m,nmk->nk",old.WEIGHTS,xw);scalar=np.linalg.norm(xw,axis=2)@old.WEIGHTS
    ys=np.linalg.norm(yw,axis=1);event=ys<2;vote=(np.linalg.norm(xw,axis=2)<2)@old.WEIGHTS
    phase=h*np.pi/12;features=np.column_stack((scalar,np.linalg.norm(f,axis=1),vote,np.sin(phase),np.cos(phase),lead/24))
    err=np.column_stack((t-y,dew-td,np.log1p(t-dew)-np.log1p(y-td)))
    for lo,hi in old.LEADS.values():
        residual=[]
        for init in np.unique(i):
            ix=np.flatnonzero((i==init)&(lead>=lo)&(lead<=hi));cut=init-H
            # Fixture source at init+8h; label independently received at valid+5min.
            train=(i<init)&(v>cut-30*DAY)&(v+300<=cut)&(i+8*H<=cut)&(lead>=lo)&(lead<=hi)
            if not old.eligible(train,d):continue
            if track=="wind":
                if not event_support(train,event,d):continue
                model=make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000,random_state=20261213))
                model.fit(features[train],event[train]);ps=dict(zip(ix,model.predict_proba(features[ix])[:,1]))
                clim=float((event[train].sum()+.5)/(train.sum()+1))
            # Rehearsal outages affect residual availability too; do not train residuals on absent cycles.
            outage=init in (START+DAY,START+2*DAY)
            pending=[]
            for j in ix:
                cell=train&(h==h[j]);use=cell if old.eligible(cell,d,10,10) else train
                m=train if track=="wind" else use
                last_valid=int(v[m].max());last_receipt=last_valid+300
                if track=="moisture":
                    tc,cap,log=pred(t[j],dew[j],err[use].mean(axis=0))
                    p={"raw":[float(t[j]),float(dew[j])],"cap30":[float(tc),float(cap)],"log30":[float(tc),float(log)]}
                    label=[float(y[j]),float(td[j])];source=[xt[j].tolist(),xd[j].tolist()]
                    fit_material=err[use].tolist()
                elif track=="wind":
                    vv=f[j]-(f[use]-yw[use]).mean(axis=0)
                    speed=max(0.,float(scalar[j]-(scalar[use]-ys[use]).mean()))
                    z=rescale(vv,f[j],speed)
                    if z is None:continue
                    p={"raw":f[j].tolist(),"scalar_bias":z.tolist(),"probability":{"raw_vote":float(vote[j]),"climatology":clim,"logistic":float(ps[j])}}
                    label=yw[j].tolist();source=xw[j].tolist();fit_material={"features":features[train].tolist(),"event":event[train].astype(int).tolist(),"point_errors":(f[use]-yw[use]).tolist(),"speed_errors":(scalar[use]-ys[use]).tolist()}
                else:
                    center=float(t[j]-err[use,0].mean())
                    # Only previous issued synthetic centers; labels must have arrived by cut.
                    a,_,_=select_residuals([z for z in residual if z[1]+300<=cut],init,int(h[j]))
                    if not outage:pending.append((int(init),int(v[j]),float(y[j]-center)))
                    if a is None:continue
                    l,u=np.quantile([z[2] for z in a],[.1,.9])
                    p={"raw":[old.weighted_quantile(xt[j],old.WEIGHTS,.1),old.weighted_quantile(xt[j],old.WEIGHTS,.9)],"global80":[center+float(l),center+float(u)]}
                    p={k:list(map(float,z)) for k,z in p.items()};label=float(y[j]);source=xt[j].tolist()
                    fit_material={"point":err[use,0].tolist(),"residuals":[list(z) for z in a]}
                    last_valid=max(last_valid,max(z[1] for z in a));last_receipt=last_valid+300
                if init>=START and not outage:
                    yield int(init),int(v[j]),p,label,core.sha(source),core.sha(fit_material),last_valid,last_receipt
            residual.extend(pending)
def scoring_smoke(track,rows):
    # Exercise score formulas; never publish synthetic skill values.
    if track=="moisture":
        for _,p,y in rows:
            for a,b in p.values():
                assert b<=a and 0<=rh(a,b)<=100.000001
                assert math.isfinite(abs(a-y[0])+abs(b-y[1])+abs(rh(a,b)-rh(*y)))
        return ["T_MAE","Td_MAE","derived_RH_MAE","physical_consistency"]
    if track=="wind":
        event=[int(math.hypot(*y)<2) for _,_,y in rows]
        assert len(set(event))==2
        for k in ("raw_vote","climatology","logistic"):
            assert math.isfinite(brier_score_loss(event,[p["probability"][k] for _,p,_ in rows]))
        for _,p,y in rows:
            for k in ("raw","scalar_bias"):
                assert math.isfinite(math.dist(p[k],y)+abs(math.hypot(*p[k])-math.hypot(*y)))
        return ["speed_MAE","vector_MAE","lowwind_Brier"]
    for _,p,y in rows:
        for l,u in p.values():
            assert math.isfinite(u-l+10*max(l-y,0)+10*max(y-u,0))
    return ["coverage","width","interval_score"]
def run(track,out):
    protocol=Path("audit/local_weather_signatures/NWP_PROSPECTIVE_PROTOCOL_DRAFT.json")
    q=json.loads(protocol.read_text());assert q["no_live_activation"] and tuple(q["schedule"]["core"])==tuple(old.CORE)
    freeze=hashlib.sha256(protocol.read_bytes()).hexdigest();cycles=range(START,START+DAYS*DAY,12*H)
    fk=b"synthetic-secondary-forecast";lk=b"synthetic-secondary-label"
    predictions={(i,v):(p,y,s,f,a,b) for i,v,p,y,s,f,a,b in prepared(track,history())}
    with tempfile.TemporaryDirectory() as w:
        c=led.db(Path(w)/"ledger.db",track,[stamp(i) for i in cycles],list(LEADS),freeze);sd=led.schedule_digest(c)
        labels={};late=0
        for i in cycles:
            for h in LEADS:
                v=i+h*H
                if i==START+DAY:continue
                p=dict(schema=led.VERSION,synthetic=True,track=track,init=stamp(i),valid=stamp(v),freeze=freeze,issued=stamp(i+8*H+60))
                if (i,v) not in predictions:p.update(status="abstained",reason="source_missing" if i==START+2*DAY else "fit_unavailable",forecasts=None)
                else:
                    f,y,s,z,a,b=predictions[i,v];labels[v]=y
                    p.update(status="issued",forecasts=f,source_sha256=s,fit_sha256=z,last_source_receipt=stamp(i+8*H),last_training_valid=stamp(a),last_training_receipt=stamp(b))
                if i==START and h==12:
                    try:led.issue(c,track,p,core.witnessed(p,stamp(i+8*H+1201),fk,"forecast"),fk)
                    except ValueError:late+=1
                    else:raise AssertionError("late")
                led.issue(c,track,p,core.witnessed(p,stamp(i+8*H+120),fk,"forecast"),fk)
        for j,(v,y) in enumerate(sorted(labels.items())):
            if j%31==0:continue
            p=dict(schema=led.VERSION,synthetic=True,track=track,station="WAWP",valid=stamp(v),received=stamp(v+300),qc=True,unit="kt" if track=="wind" else "degC",value=y)
            led.label(c,track,p,core.witnessed(p,stamp(v+360),lk,"label"),lk)
        final=stamp(START+(DAYS+5)*DAY);counts,matched=led.report(c,track,final,fk,lk,sd)
        assert counts["expected"]==2380 and counts["absent"]==85 and counts["abstained"]>=85 and counts["matched"]>1900 and counts["missing_label"]>0 and late==1
        scores=scoring_smoke(track,matched)
        backup=sqlite3.connect(Path(w)/"copy.db");c.backup(backup);backup.close();c.close()
        c=sqlite3.connect(Path(w)/"copy.db");assert c.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
        assert led.report(c,track,final,fk,lk,sd)==(counts,matched)
        c.execute("DROP TRIGGER issues_UPDATE");c.execute("UPDATE issues SET payload=json_set(payload,'$.track','tampered') WHERE rowid=(SELECT min(rowid) FROM issues)")
        try:led.report(c,track,final,fk,lk,sd)
        except ValueError:pass
        else:raise AssertionError("tamper")
        c.close()
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(schema="wawp-secondary-rehearsal-v1",track=track,status="synthetic_only",counts=counts,score_formulas_exercised=scores,late_rejected=late,backup_restore=True,tamper_detected=True,real_data=False,skill_values_released=False),indent=2)+"\n")
if __name__=="__main__":run(sys.argv[1],Path(sys.argv[2]))
