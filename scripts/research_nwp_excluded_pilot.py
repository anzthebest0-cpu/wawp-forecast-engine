"""Offline 14-day synthetic rehearsal. No live data, credentials, or skill claims."""
import hashlib,json,math,sqlite3,sys,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
import numpy as np
from scripts import research_nwp_validation_ledger as ledger
from scripts import research_nwp_variable_calibration as old
from scripts.research_astra_robust_joint import pred,rh
from scripts.research_nwp_refinement import rescale
from scripts.research_nwp_followup import select_residuals
UTC=timezone.utc
DAY=86400
H=3600
START=int(datetime(2030,1,1,tzinfo=UTC).timestamp())
DAYS=14
LEADS=range(12,97)
def stamp(t):return datetime.fromtimestamp(int(t),UTC).isoformat()
def fixture(i,v):
    # Artificial data; not a local climatology.
    h=(v//H+8)%24
    y=28+2*math.sin(2*math.pi*h/24)+.4*math.sin(v/DAY/3)
    x=np.array([y+1.1+.4*math.sin(h/24*2*math.pi)+.25*j+.2*math.cos((i+v)/H/7+j) for j in range(7)])
    return y,x
def history():
    rows=[]
    for i in range(START-45*DAY,START+DAYS*DAY,12*H):
        for h in LEADS:
            v=i+h*H;y,x=fixture(i,v)
            rows.append((i,v,y,float(x@old.WEIGHTS),i+8*H,v+300,h))
    return np.array(rows,dtype=float)
def fit(rows,init,lead):
    # Same 30-day rolling and 10-day/10-pair local hour fallback gates as historical candidate.
    lo,hi=next((a,b) for a,b in old.LEADS.values() if a<=lead<=b)
    i,v,y,x,source_receipt,label_receipt,h=rows.T
    cutoff=init-H
    m=(i<init)&(v<=cutoff)&(v>cutoff-30*DAY)&(label_receipt<=cutoff)&(source_receipt<=cutoff)&(h>=lo)&(h<=hi)
    d=((v+8*H)//DAY).astype(int);hour=((v+8*H)//H%24).astype(int)
    if not old.eligible(m,d):return None
    cell=m&(hour==(init+lead*H+8*H)//H%24)
    local=old.eligible(cell,d,10,10)
    use=cell if local else m
    return dict(bias=float(np.mean(x[use]-y[use])),n=int(use.sum()),days=int(len(np.unique(d[use]))),
                local=bool(local),last_valid=int(v[use].max()),last_receipt=int(label_receipt[use].max()),
                fit_sha256=hashlib.sha256(rows[use].tobytes()).hexdigest())
def secondary_fixtures():
    t,c,l=pred(np.array([29.,30.]),np.array([28.,29.]),np.array([[1.,1.],[-3.,-4.],[.1,.2]]))
    assert np.all(c<=t) and np.all(l<=t) and np.all((rh(t,c)>=0)&(rh(t,c)<=100))
    vec=rescale(np.array([1.,2.]),np.array([1.,2.]),3.)
    assert abs(float(np.linalg.norm(vec))-3)<1e-9
    init=START;history=[(init-4*DAY,init-j*H,1.) for j in range(1,24*18)]
    a,b,mode=select_residuals(history,init,0)
    assert mode=="global_fallback" and a==b
    return {"thermodynamic_bounds":"pass","vector_magnitude":"pass","residual_fallback":"pass",
            "lowwind_end_to_end":"not_implemented","secondary_ledger":"not_implemented"}
def run(out):
    protocol=Path("audit/local_weather_signatures/NWP_PROSPECTIVE_PROTOCOL_DRAFT.json")
    q=json.loads(protocol.read_text());assert q["no_live_activation"] and q["status"]=="draft_blocked_not_signed_not_activated"
    assert tuple(q["schedule"]["core"])==tuple(old.CORE)
    freeze=hashlib.sha256(protocol.read_bytes()).hexdigest()
    fk=b"synthetic-forecast-only-fixture";lk=b"synthetic-label-only-fixture"
    rows=history();cycles=range(START,START+DAYS*DAY,12*H)
    with tempfile.TemporaryDirectory(prefix="wawp-synthetic-pilot-") as w:
        c=ledger.db(Path(w)/"ledger.db")
        ledger.plan(c,[stamp(i) for i in cycles],list(LEADS),freeze)
        issued=abstained=absent=0;fallback=0;valids=set();rejected_late=0
        for i in cycles:
            # Deliberate entire-cycle outage and a second cycle of explicit abstentions.
            for lead in LEADS:
                v=i+lead*H
                if i==START+DAY:
                    absent+=1;continue
                p=dict(schema=ledger.VERSION,synthetic=True,init=stamp(i),valid=stamp(v),freeze=freeze,issued=stamp(i+8*H+60))
                if i==START+2*DAY:
                    p.update(status="abstained",reason="source_missing",forecasts=None);abstained+=1
                else:
                    f=fit(rows,i,lead)
                    assert f is not None
                    y,x=fixture(i,v);raw=float(x@old.WEIGHTS)
                    p.update(status="issued",source_sha256=ledger.sha(x.tolist()),fit_sha256=f["fit_sha256"],
                             last_source_receipt=stamp(i+8*H),last_training_valid=stamp(f["last_valid"]),
                             last_training_receipt=stamp(f["last_receipt"]),forecasts={"raw_T":raw,"candidate_T":raw-f["bias"]})
                    fallback+=not f["local"];issued+=1;valids.add(v)
                if i==START and lead==12:
                    try:ledger.issue(c,p,ledger.witnessed(p,stamp(i+8*H+1201),fk,"forecast"),fk)
                    except ValueError:rejected_late+=1
                    else:raise AssertionError("late record accepted")
                ledger.issue(c,p,ledger.witnessed(p,stamp(i+8*H+120),fk,"forecast"),fk)
        # One synthetic observation for each valid hour; intentionally omit every 31st.
        for j,v in enumerate(sorted(valids)):
            if j%31==0:continue
            y,_=fixture(START,v)
            p=dict(schema=ledger.VERSION,synthetic=True,station="WAWP",valid=stamp(v),received=stamp(v+300),qc=True,unit="degC",temperature=y)
            ledger.label(c,p,ledger.witnessed(p,stamp(v+360),lk,"label"),lk)
        final=stamp(START+(DAYS+5)*DAY)
        score=ledger.report(c,final,fk,lk);counts=score["counts"]
        assert counts["expected"]==DAYS*2*len(LEADS) and counts["absent"]==absent and counts["abstained"]==abstained
        assert counts["matched"]+counts["missing_label"]==issued and counts["missing_label"]>0 and rejected_late==1
        # Restore through SQLite backup and recheck all signed fixture records.
        backup=sqlite3.connect(Path(w)/"backup.db");c.backup(backup);backup.close();c.close()
        restored=sqlite3.connect(Path(w)/"backup.db")
        assert restored.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
        assert ledger.report(restored,final,fk,lk)==score
        # Deliberately bypass the trigger to simulate privileged modification; signature must fail.
        restored.execute("DROP TRIGGER issues_UPDATE")
        restored.execute("UPDATE issues SET payload=json_set(payload,'$.forecasts.raw_T',99) WHERE rowid=(SELECT min(rowid) FROM issues)")
        try:ledger.report(restored,final,fk,lk)
        except ValueError:tamper=True
        else:raise AssertionError("tamper undetected")
        restored.close()
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(schema="wawp-excluded-synthetic-pilot-v1",status="synthetic_only_not_live",days=DAYS,cycles=DAYS*2,
        counts=counts,fit_local_fallback_pairs=int(fallback),late_receipt_rejections=rejected_late,restore_verified=True,
        tamper_detected=tamper,secondary_smoke_checks=secondary_fixtures(),
        limits=["No actual provider or AWOS calls; all data and witnesses fabricated","No independent timestamps or encrypted offsite custody","No secondary end-to-end scoring or production activation","No synthetic MAE reported as skill"]),indent=2)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]))
