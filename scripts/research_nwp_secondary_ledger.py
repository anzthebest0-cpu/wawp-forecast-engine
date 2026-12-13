"""Secondary parameter synthetic ledger. No real input or activation path."""
import sqlite3,json,math
from scripts import research_nwp_validation_ledger as core
VERSION="wawp-secondary-fixture-v1"
TRACKS=("moisture","wind","uncertainty")
def fields(track):
    return {"moisture":("raw","cap30","log30"),"wind":("raw","scalar_bias","probability"),"uncertainty":("raw","global80")}[track]
def numeric(x,lo,hi):return core.num(x) and lo<=x<=hi
def pair(x,lo,hi):
    return isinstance(x,list) and len(x)==2 and all(numeric(v,lo,hi) for v in x)
def validate_forecast(track,f):
    if not isinstance(f,dict) or set(f)!=set(fields(track)):raise ValueError("fields")
    if track=="moisture":
        if any(not pair(x,-50,55) or x[1]>x[0] for x in f.values()):raise ValueError("physical T/Td")
    elif track=="wind":
        if any(not pair(f[k],-150,150) or math.hypot(*f[k])>150 for k in ("raw","scalar_bias")):raise ValueError("vector")
        if not isinstance(f["probability"],dict) or set(f["probability"])!={"raw_vote","climatology","logistic"} or not all(numeric(x,0,1) for x in f["probability"].values()):raise ValueError("probability")
    else:
        if any(not pair(x,-50,55) or x[0]>x[1] for x in f.values()):raise ValueError("interval")
def validate_label(track,p):
    expected={"moisture":"degC","wind":"kt","uncertainty":"degC"}[track]
    if p.get("unit")!=expected:raise ValueError("label units")
    y=p["value"]
    if track=="moisture":
        if not pair(y,-50,55) or y[1]>y[0]:raise ValueError("label T/Td")
    elif track=="wind":
        if not pair(y,-150,150) or math.hypot(*y)>150:raise ValueError("label wind")
    elif not numeric(y,-50,55):raise ValueError("label T")
def db(path,track,cycles,leads,freeze):
    if track not in TRACKS:raise ValueError("track")
    c=core.db(path);core.plan(c,cycles,leads,freeze)
    return c
def verify_issue(c,track,p,r,key):
    if p.get("schema")!=VERSION or p.get("synthetic") is not True or p.get("track")!=track:raise ValueError("fixture identity")
    i,v=core.identity(p["init"],p["valid"]);row=c.execute("SELECT freeze FROM slots WHERE init=? AND valid=?",(i,v)).fetchone()
    if not row or p.get("freeze")!=row[0]:raise ValueError("slot")
    s=core.sec(p["issued"]);w=core.verify(p,r,key,"forecast")
    if not i+28800<=s<=w<=i+30000 or w>=v:raise ValueError("late")
    if p.get("status")=="issued":
        if not all(core.validhash(p.get(k)) for k in ("source_sha256","fit_sha256")):raise ValueError("provenance")
        a,b,z=map(core.sec,(p["last_training_valid"],p["last_training_receipt"],p["last_source_receipt"]))
        if not a<=b<=i-3600 or not i<=z<=s:raise ValueError("leakage")
        validate_forecast(track,p["forecasts"])
    elif p.get("status")=="abstained":
        if p.get("reason") not in ("source_missing","fit_unavailable","stale_observation","clock_untrusted") or p.get("forecasts") is not None:raise ValueError("abstention")
    else:raise ValueError("status")
    return i,v,w
def issue(c,track,p,r,key):
    i,v,_=verify_issue(c,track,p,r,key)
    with c:c.execute("INSERT INTO issues VALUES (?,?,?,?)",(i,v,core.canonical(p).decode(),core.canonical(r).decode()))
def verify_label(c,track,p,r,key):
    if p.get("schema")!=VERSION or p.get("synthetic") is not True or p.get("track")!=track or p.get("station")!="WAWP" or p.get("qc") is not True:raise ValueError("label")
    v,a=map(core.sec,(p["valid"],p["received"]));w=core.verify(p,r,key,"label")
    if v%3600 or not v<=a<=w or not c.execute("SELECT 1 FROM slots WHERE valid=?",(v,)).fetchone():raise ValueError("label timing")
    validate_label(track,p);return v,w
def label(c,track,p,r,key):
    v,_=verify_label(c,track,p,r,key)
    with c:c.execute("INSERT INTO labels VALUES (?,?,?)",(v,core.canonical(p).decode(),core.canonical(r).decode()))
def schedule_digest(c):
    return core.sha([list(x) for x in c.execute("SELECT init,valid,freeze FROM slots ORDER BY init,valid")])
def report(c,track,now,fk,lk,expected_digest):
    if schedule_digest(c)!=expected_digest:raise ValueError("schedule tamper")
    n=core.sec(now);counts=dict(expected=0,not_due=0,absent=0,abstained=0,pending_label=0,missing_label=0,matched=0);matched=[]
    for i,v,f,p,r,l,s in c.execute("SELECT s.init,s.valid,s.freeze,i.payload,i.receipt,l.payload,l.receipt FROM slots s LEFT JOIN issues i ON s.init=i.init AND s.valid=i.valid LEFT JOIN labels l ON s.valid=l.valid ORDER BY s.init,s.valid"):
        counts["expected"]+=1
        if n<i+30000:counts["not_due"]+=1;continue
        if p is None:counts["absent"]+=1;continue
        p,r=json.loads(p),json.loads(r);a,b,w=verify_issue(c,track,p,r,fk)
        if (a,b)!=(i,v) or w>n:raise ValueError("forecast tamper")
        if p["status"]=="abstained":counts["abstained"]+=1;continue
        if n<v:counts["pending_label"]+=1;continue
        if l is None:counts["missing_label"]+=1;continue
        l,s=json.loads(l),json.loads(s);a,w=verify_label(c,track,l,s,lk)
        if a!=v:raise ValueError("label tamper")
        if w>n:counts["missing_label"]+=1;continue
        counts["matched"]+=1;matched.append((v,p["forecasts"],l["value"]))
    assert counts["expected"]==sum(v for k,v in counts.items() if k!="expected")
    return counts,matched
