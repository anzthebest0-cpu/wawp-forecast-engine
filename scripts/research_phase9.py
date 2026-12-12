"""Phase 9 prospective kernel. Synthetic CI only; no live source or destination configured.
Callers must establish authorized private custody and trusted receipt clock before activation.
"""
from __future__ import annotations
import datetime as dt,hashlib,json,math,os,stat
from pathlib import Path
import numpy as np
from scripts import research_historical_robustness as h
from scripts.research_phase7 import model
from scripts.research_phase8 import matrix,FROZEN_CANDIDATES
UTC=dt.timezone.utc
HORIZONS={"15":15,"30":30,"60":60,"direct_hourly_60":60}
NAMES=("climatology","logistic_state","logistic_pressure","candidate_state","candidate_pressure")
def iso(t):return t.astimezone(UTC).isoformat()
def utc(t):
    if isinstance(t,str):t=dt.datetime.fromisoformat(t)
    if t.tzinfo is None:raise ValueError("timezone required")
    return t.astimezone(UTC)
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(canonical(x)).hexdigest()
def clock_row(issue,state,p):
    loc=utc(issue)+dt.timedelta(hours=8);minute=loc.hour*60+loc.minute
    a=2*math.pi*minute/1440;b=2*math.pi*(loc.month-1)/12
    return dict(month=loc.month,minute=minute,clock=[math.sin(a),math.cos(a),math.sin(2*a),math.cos(2*a),math.sin(b),math.cos(b)],state=list(state),pressure_raw=list(p),dry=state[-1]==0)
def fit_training(rows,key):
    # Only original 2025 train, never selection or future. Inputs must be approved source-derived.
    if key not in HORIZONS:raise ValueError("target")
    if any(r["stage"]!="train" or not "2025-01-01"<=r["day"]<"2025-10-01" for r in rows):raise ValueError("non-training rows")
    y=h.labels(rows,.5)
    if not h.trainable(rows,y):raise ValueError("training support")
    m={}
    for name,k,variant in (("logistic_state","logistic","state"),("logistic_pressure","logistic","pressure"),("candidate_state",FROZEN_CANDIDATES[key],"state"),("candidate_pressure",FROZEN_CANDIDATES[key],"pressure")):
        obj=model(k);obj.fit(matrix(rows,variant),y);m[name]=(obj,variant)
    bins={}
    for row,v in zip(rows,y):
        k=(row["month"],row["minute"]);a=bins.setdefault(k,[0,0]);a[0]+=int(v);a[1]+=1
    return {"models":m,"climatology":bins,"prior":float((y.sum()+.5)/(len(y)+1)),"training_digest":digest(rows),"target":key}
def predict(bundle,row):
    a=bundle["climatology"].get((row["month"],row["minute"]),[0,0]);p={"climatology":(a[0]+20*bundle["prior"])/(a[1]+20)}
    for k,(obj,v) in bundle["models"].items():p[k]=float(obj.predict_proba(matrix([row],v))[0,1])
    if set(p)!=set(NAMES) or any(not math.isfinite(v) or not 0<=v<=1 for v in p.values()):raise ValueError("probability")
    return p
def private_dir(path):
    p=Path(path);s=p.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700:raise ValueError("owner-only directory required")
    return p
def write_once(directory,name,value):
    p=private_dir(directory)
    if not name or Path(name).name!=name:raise ValueError("filename")
    raw=canonical(value)+b"\n";fd=os.open(p/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    return hashlib.sha256(raw).hexdigest()
def issue_record(bundle,freeze,issue,received,records):
    issue,received,freeze_time=utc(issue),utc(received),utc(freeze["time"])
    key=bundle["target"];lead=HORIZONS[key]
    if freeze["status"]!="synthetic_fixture_only":raise ValueError("real activation not implemented")
    if bundle["training_digest"]!=freeze["training_digest"]:raise ValueError("bundle mismatch")
    if issue.second or issue.microsecond or issue.minute%15 or (key=="direct_hourly_60" and issue.minute):raise ValueError("issue clock")
    if issue-dt.timedelta(minutes=64)<=freeze_time or not issue<=received<=issue+dt.timedelta(minutes=2):raise ValueError("freeze or receipt clock")
    # Source minute records must have been received by issue-time capture, with same declared schema era.
    # Missing input yields an explicit missing forecast, never a later backfill.
    rows={};eras=set()
    for rec in records:
        t=utc(rec["valid"]);a=utc(rec["received"])
        if not issue-dt.timedelta(minutes=64)<=t<=issue or not t<=a<=received:raise ValueError("noncausal source")
        seconds=(t-issue).total_seconds()
        if seconds%60 or seconds in rows:raise ValueError("timestamp conflict")
        rows[seconds]=rec["fields"];eras.add(rec["era"])
    base={"schema":"wawp-phase9-issue-v1","target":key,"issue":iso(issue),"captured":iso(received),"end":iso(issue+dt.timedelta(minutes=lead)),"freeze_digest":digest(freeze),"synthetic":True}
    if len(eras)!=1 or len(rows)!=65:return dict(base,status="missing_features",probabilities=None)
    def get(m,f):return rows.get(m*60,{}).get(f)
    features=h.features(get,0)
    if features is None:return dict(base,status="missing_features",probabilities=None)
    state,p,_,_=features
    row=clock_row(issue,state,p)
    return dict(base,status="issued",probabilities=predict(bundle,row),dry_antecedent=row["dry"])
def verify_record(forecast,label,now):
    now=utc(now);start=utc(forecast["issue"]);end=utc(forecast["end"])
    if now<end:raise ValueError("target not matured")
    if forecast["status"]!="issued":return {"status":"missing_forecast"}
    if label is None:return {"status":"missing_label"}
    if label["source"]!="synthetic_fixture" or not label.get("qc_passed") or label["target"]!=forecast["target"]:raise ValueError("label provenance")
    if utc(label["start"])!=start or utc(label["end"])!=end or not end<=utc(label["received"])<=now:raise ValueError("label interval or receipt")
    rain=label["rain_mm"]
    if not isinstance(rain,(int,float)) or not math.isfinite(rain) or rain<0:raise ValueError("rain amount")
    return {"status":"matched","forecast_digest":digest(forecast),"event":int(rain>=.5)}
def score_pairs(forecasts,labels,now):
    # Synthetic-only matching with duplicate rejection and explicit missing counts.
    fs={};ls={}
    for row in forecasts:
        key=(row["target"],row["issue"])
        if key in fs:raise ValueError("duplicate forecast")
        fs[key]=row
    for row in labels:
        key=(row["target"],row["start"])
        if key in ls:raise ValueError("duplicate label")
        ls[key]=row
    counts={"matched":0,"missing_label":0,"missing_forecast":0,"pending":0};matched=[]
    for key,f in fs.items():
        if utc(now)<utc(f["end"]):counts["pending"]+=1;continue
        v=verify_record(f,ls.get(key),now);counts[v["status"]]+=1
        if v["status"]=="matched":matched.append((f,v))
    return counts,matched
