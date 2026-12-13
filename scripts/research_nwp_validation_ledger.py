"""Synthetic-only NWP ledger; local fixture signatures are not independent trusted time."""
import sqlite3,json,hashlib,hmac,math
from datetime import datetime,timezone
VERSION="synthetic-nwp-ledger-v1"
FIELDS=("raw_T","candidate_T")
def sec(t):
    if isinstance(t,str):t=datetime.fromisoformat(t)
    if not isinstance(t,datetime) or t.tzinfo is None or t.microsecond:raise ValueError("aware whole seconds")
    return int(t.timestamp())
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(x):return hashlib.sha256(canonical(x)).hexdigest()
def sign(x,key):return hmac.new(key,canonical(x),hashlib.sha256).hexdigest()
def validhash(s):return isinstance(s,str) and len(s)==64 and all(c in "0123456789abcdef" for c in s)
def num(x):return type(x) in (int,float) and math.isfinite(x)
def identity(i,v):
    i,v=sec(i),sec(v)
    if i%43200 or v%3600 or not 12*3600<=v-i<=96*3600:raise ValueError("cycle or lead")
    return i,v
def db(path):
    c=sqlite3.connect(path);c.execute("PRAGMA foreign_keys=ON")
    c.executescript("""
    CREATE TABLE slots(init INTEGER,valid INTEGER,freeze TEXT NOT NULL,PRIMARY KEY(init,valid));
    CREATE TABLE issues(init INTEGER,valid INTEGER,payload TEXT NOT NULL,receipt TEXT NOT NULL,PRIMARY KEY(init,valid),FOREIGN KEY(init,valid) REFERENCES slots(init,valid));
    CREATE TABLE labels(valid INTEGER PRIMARY KEY,payload TEXT NOT NULL,receipt TEXT NOT NULL);
    """)
    for t in ("slots","issues","labels"):
        for op in ("UPDATE","DELETE"):
            c.execute(f"CREATE TRIGGER {t}_{op} BEFORE {op} ON {t} BEGIN SELECT RAISE(ABORT,'append only'); END")
    return c
def plan(c,cycles,leads,freeze):
    if not validhash(freeze) or not cycles or not leads:raise ValueError("schedule")
    with c:
        for i in cycles:
            for h in leads:
                if type(h) is not int:raise ValueError("lead")
                a,b=identity(i,datetime.fromtimestamp(sec(i)+h*3600,timezone.utc))
                c.execute("INSERT INTO slots VALUES (?,?,?)",(a,b,freeze))
def witnessed(payload,received,key,kind):
    # Fixture simulates an external receipt. Real witness must be independently controlled.
    q=dict(kind=kind,sha256=sha(payload),witness_time=sec(received),synthetic=True)
    return dict(q,signature=sign(q,key))
def verify(payload,r,key,kind):
    q={k:v for k,v in r.items() if k!="signature"}
    if q.get("kind")!=kind or q.get("synthetic") is not True or q.get("sha256")!=sha(payload) or type(q.get("witness_time")) is not int or not hmac.compare_digest(str(r.get("signature","")),sign(q,key)):raise ValueError("witness")
    return q["witness_time"]
def issue(c,p,r,key):
    if p.get("schema")!=VERSION or p.get("synthetic") is not True:raise ValueError("synthetic only")
    i,v=identity(p["init"],p["valid"]);row=c.execute("SELECT freeze FROM slots WHERE init=? AND valid=?",(i,v)).fetchone()
    if not row or p.get("freeze")!=row[0]:raise ValueError("slot/freeze")
    s=sec(p["issued"]);w=verify(p,r,key,"forecast")
    if not i+8*3600<=s<=w<=i+8*3600+1200 or w>=v:raise ValueError("late issue or receipt")
    status=p.get("status")
    if status=="issued":
        if not validhash(p.get("source_sha256")) or not validhash(p.get("fit_sha256")):raise ValueError("source/fit")
        if not i<=sec(p["last_source_receipt"])<=s or max(sec(p["last_training_valid"]),sec(p["last_training_receipt"]))>i-3600 or sec(p["last_training_receipt"])<sec(p["last_training_valid"]):raise ValueError("leakage")
        f=p.get("forecasts",{})
        if set(f)!=set(FIELDS) or any(not num(x) or not -50<=x<=55 for x in f.values()):raise ValueError("forecast")
    elif status=="abstained":
        if p.get("reason") not in ("source_missing","fit_unavailable","stale_observation","clock_untrusted") or p.get("forecasts") is not None:raise ValueError("abstention")
    else:raise ValueError("status")
    with c:c.execute("INSERT INTO issues VALUES (?,?,?,?)",(i,v,canonical(p).decode(),canonical(r).decode()))
def label(c,p,r,key):
    if p.get("schema")!=VERSION or p.get("synthetic") is not True or p.get("qc") is not True or p.get("station")!="WAWP" or p.get("unit")!="degC":raise ValueError("label")
    v=sec(p["valid"]);rec=sec(p["received"]);w=verify(p,r,key,"label")
    if v%3600 or not v<=rec<=w or not num(p.get("temperature")) or not -50<=p["temperature"]<=55:raise ValueError("label timing/value")
    if not c.execute("SELECT 1 FROM slots WHERE valid=?",(v,)).fetchone():raise ValueError("unscheduled label")
    with c:c.execute("INSERT INTO labels VALUES (?,?,?)",(v,canonical(p).decode(),canonical(r).decode()))
def report(c,now,forecast_key,label_key):
    n=sec(now);counts=dict(expected=0,not_due=0,absent=0,abstained=0,pending_label=0,missing_label=0,matched=0);gain=[]
    for i,v,freeze,p,r,l,s in c.execute("SELECT s.init,s.valid,s.freeze,i.payload,i.receipt,l.payload,l.receipt FROM slots s LEFT JOIN issues i ON s.init=i.init AND s.valid=i.valid LEFT JOIN labels l ON s.valid=l.valid"):
        counts["expected"]+=1
        if n<i+8*3600+1200:counts["not_due"]+=1;continue
        if p is None:counts["absent"]+=1;continue
        p,r=json.loads(p),json.loads(r);w=verify(p,r,forecast_key,"forecast")
        if p["freeze"]!=freeze or sec(p["init"])!=i or sec(p["valid"])!=v or w>n or w>=v or w>i+8*3600+1200:raise ValueError("issue tamper")
        if p["status"]=="abstained":counts["abstained"]+=1;continue
        if n<v:counts["pending_label"]+=1;continue
        if l is None:counts["missing_label"]+=1;continue
        l,s=json.loads(l),json.loads(s);w=verify(l,s,label_key,"label")
        if sec(l["valid"])!=v or w>n or w<v:raise ValueError("label tamper")
        counts["matched"]+=1;y=l["temperature"];f=p["forecasts"];gain.append(abs(f["raw_T"]-y)-abs(f["candidate_T"]-y))
    if sum(x for k,x in counts.items() if k!="expected")!=counts["expected"]:raise ValueError("denominator")
    return dict(status="synthetic_only",counts=counts,mae_gain=sum(gain)/len(gain) if gain else None)
