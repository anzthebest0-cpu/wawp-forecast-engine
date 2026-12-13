"""Small shared-slot integration and score contract; synthetic only, no skill claims."""
import math,json,sys,sqlite3,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
from scripts import research_nwp_validation_ledger as core
from scripts import research_nwp_secondary_ledger as sec
TRACKS=("temperature",*sec.TRACKS)
H=3600
def direction(v):
    return math.degrees(math.atan2(-v[0],-v[1]))%360
def circular(a,b):return abs((a-b+180)%360-180)
def rh(t,d):
    return 100*math.exp(17.625*d/(243.04+d)-17.625*t/(243.04+t))
def interval_score(l,u,y):return u-l+10*max(l-y,0)+10*max(y-u,0)
def reliability(p,y):
    if len(p)!=len(y) or not p or any(not core.num(x) or not 0<=x<=1 for x in p) or any(type(v) is not int or v not in (0,1) for v in y):raise ValueError("probabilities")
    bins=[dict(n=0,p=0.,y=0) for _ in range(10)]
    for a,b in zip(p,y):
        z=bins[min(int(a*10),9)];z["n"]+=1;z["p"]+=a;z["y"]+=b
    return [dict(bin=j,n=z["n"],mean_p=z["p"]/z["n"] if z["n"] else None,frequency=z["y"]/z["n"] if z["n"] else None) for j,z in enumerate(bins)]
def metrics(track,rows):
    if not rows:return {}
    out={}
    if track=="temperature":
        for k in ("raw_T","candidate_T"):out[k]={"mae":sum(abs(p[k]-y) for p,y in rows)/len(rows)}
    elif track=="moisture":
        for k in sec.fields(track):
            out[k]=dict(T_mae=sum(abs(p[k][0]-y[0]) for p,y in rows)/len(rows),Td_mae=sum(abs(p[k][1]-y[1]) for p,y in rows)/len(rows),derived_RH_mae=sum(abs(rh(*p[k])-rh(*y)) for p,y in rows)/len(rows))
    elif track=="wind":
        # Common direction cohort: observed AND both forecast speeds >=2 kt.
        common=[(p,y) for p,y in rows if min(math.hypot(*y),math.hypot(*p["raw"]),math.hypot(*p["scalar_bias"]))>=2]
        for k in ("raw","scalar_bias"):
            out[k]=dict(speed_mae=sum(abs(math.hypot(*p[k])-math.hypot(*y)) for p,y in rows)/len(rows),vector_mae=sum(math.dist(p[k],y) for p,y in rows)/len(rows),direction_n=len(common),direction_mae=sum(circular(direction(p[k]),direction(y)) for p,y in common)/len(common) if common else None)
        event=[int(math.hypot(*y)<2) for p,y in rows]
        for k in ("raw_vote","climatology","logistic"):
            prob=[p["probability"][k] for p,y in rows]
            out[k]=dict(brier=sum((a-b)**2 for a,b in zip(prob,event))/len(rows),reliability=reliability(prob,event))
    else:
        for k in sec.fields(track):
            out[k]=dict(coverage=sum(p[k][0]<=y<=p[k][1] for p,y in rows)/len(rows),width=sum(p[k][1]-p[k][0] for p,y in rows)/len(rows),interval_score=sum(interval_score(*p[k],y) for p,y in rows)/len(rows))
    return out
def stamp(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
def make_fixture(track,v):
    t=28+math.sin(v/H);d=t-2
    low=(v//H)%3==0;y=[1.,0.] if low else [3.,-1.]
    return {"temperature":({"raw_T":t+1.,"candidate_T":t+.2},t),
            "moisture":({"raw":[t+1,d+.4],"cap30":[t+.2,d+.1],"log30":[t+.2,d+.2]},[t,d]),
            "wind":({"raw":[2.,1.],"scalar_bias":[1.,0.] if low else [3.,-1.],"probability":{"raw_vote":.2,"climatology":.3,"logistic":.8 if low else .1}},y),
            "uncertainty":({"raw":[t+.1,t+2],"global80":[t-1,t+1]},t)}[track]
def run(out):
    start=core.sec("2030-01-01T00:00:00+00:00");cycles=[start+i*12*H for i in range(4)];leads=[12,24,48,72,96]
    planned={(i,i+h*H) for i in cycles for h in leads};freeze="a"*64;fk=b"synthetic-forecast";lk=b"synthetic-label"
    counts={};paired={};scores={}
    with tempfile.TemporaryDirectory() as tmp:
        for k,track in enumerate(TRACKS):
            c=core.db(Path(tmp)/f"{track}.db");core.plan(c,[stamp(i) for i in cycles],leads,freeze);sd=sec.schedule_digest(c)
            labels={}
            # Different missing slot and label per parameter, overlapping valid times.
            for j,(i,v) in enumerate(sorted(planned)):
                if j==k:continue
                f,y=make_fixture(track,v);labels[v]=y
                p=dict(schema=core.VERSION if k==0 else sec.VERSION,synthetic=True,track=track,init=stamp(i),valid=stamp(v),freeze=freeze,issued=stamp(i+8*H+60),status="issued",forecasts=f,source_sha256=core.sha(f),fit_sha256="b"*64,last_source_receipt=stamp(i+8*H),last_training_valid=stamp(i-2*H),last_training_receipt=stamp(i-2*H+300))
                receipt=core.witnessed(p,stamp(i+8*H+120),fk,"forecast")
                if k==0:core.issue(c,p,receipt,fk)
                else:sec.issue(c,track,p,receipt,fk)
            for j,(v,y) in enumerate(sorted(labels.items())):
                if j==k:continue
                p=dict(schema=core.VERSION if k==0 else sec.VERSION,synthetic=True,track=track,station="WAWP",qc=True,unit="kt" if track=="wind" else "degC",valid=stamp(v),received=stamp(v+300))
                p.update(temperature=y) if k==0 else p.update(value=y)
                receipt=core.witnessed(p,stamp(v+360),lk,"label")
                if k==0:core.label(c,p,receipt,lk)
                else:sec.label(c,track,p,receipt,lk)
            now=stamp(start+10*24*H)
            counts[track]=core.report(c,now,fk,lk)["counts"] if k==0 else sec.report(c,track,now,fk,lk,sd)[0]
            assert sec.schedule_digest(c)==sd
            paired[track]={}
            for i,v,p,a,l,b in c.execute("SELECT i.init,i.valid,i.payload,i.receipt,l.payload,l.receipt FROM issues i JOIN labels l ON i.valid=l.valid"):
                p,a,l,b=map(json.loads,(p,a,l,b));core.verify(p,a,fk,"forecast");core.verify(l,b,lk,"label")
                assert core.identity(p["init"],p["valid"])==(i,v) and core.sec(l["valid"])==v
                paired[track][i,v]=(p["forecasts"],l["temperature"] if k==0 else l["value"])
            assert len(paired[track])==counts[track]["matched"]
            c.close()
        common=set.intersection(*(set(v) for v in paired.values()))
        assert 0<len(common)<min(len(v) for v in paired.values())
        for track in TRACKS:
            scores[track]=metrics(track,[paired[track][k] for k in sorted(common)])
            assert scores[track]
        # Shared temperature labels, not independent duplicated pseudo-observations.
        for key in common:
            assert paired["temperature"][key][1]==paired["moisture"][key][1][0]==paired["uncertainty"][key][1]
    # Known answers, not claimed forecast performance.
    assert circular(359,1)==2 and interval_score(1,3,4)==12
    z=reliability([0.,1.,.5],[0,1,1]);assert z[0]["n"]==z[9]["n"]==z[5]["n"]==1
    assert sum(b["n"] for b in z)==3
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(status="synthetic_only",planned_per_track=len(planned),counts=counts,common_cycle_valid_keys=len(common),common_unique_valid_hours=len({v for i,v in common}),score_contracts={k:list(v) for k,v in scores.items()},known_answer_tests="passed",skill_values_released=False,limitations=["Four distinct fixture ledgers with common-key join, not deployed unified recorder","No real data, full historical fit parity, or independent verification","Direction, reliability and interval formulas exercised; no block inference on short synthetic run"]),indent=2)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]))
