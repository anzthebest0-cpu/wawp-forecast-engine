"""Post-Astra prospective v2 contract. Synthetic-only; NOT a deployed recorder.
Old Phase9/H0 APIs are historical fixtures, not eligible activation paths.
"""
from datetime import datetime,timedelta,timezone
import math,hashlib,json
UTC=timezone.utc
TARGETS={"15":15,"30":30,"60":60,"direct_hourly_60":60}
NAMES=("climatology","logistic_state","logistic_pressure","candidate_state","candidate_pressure")
def utc(t):
    if isinstance(t,str):t=datetime.fromisoformat(t)
    if not isinstance(t,datetime) or t.tzinfo is None:raise ValueError("aware time")
    return t.astimezone(UTC)
def stamp(t):return utc(t).isoformat()
def number(v):return type(v) in (int,float) and math.isfinite(v)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def slot(target,t):
    t=utc(t)
    if target not in TARGETS or t.second or t.microsecond or t.minute%(60 if target=="direct_hourly_60" else 15):raise ValueError("slot grid")
    return target,t
def expected(start,stop,targets):
    start,stop=utc(start),utc(stop)
    if start>=stop or start.second or start.microsecond or start.minute%15 or stop.second or stop.microsecond or stop.minute%15 or not targets or len(set(targets))!=len(targets) or any(k not in TARGETS for k in targets):raise ValueError("schedule")
    out=[];t=start
    while t<stop:
        for k in targets:
            if k!="direct_hourly_60" or not t.minute:out.append(slot(k,t))
        t+=timedelta(minutes=15)
    return tuple(out)
def times(t):
    t=utc(t);return t-timedelta(minutes=2),t-timedelta(minutes=3)
def window(t,records,freeze):
    c,e=times(t);start=e-timedelta(minutes=64)
    if freeze["status"]!="synthetic_fixture_only" or utc(freeze["time"])>=start:raise ValueError("freeze or real activation")
    if not freeze.get("era") or freeze.get("station")!="WAWP" or freeze.get("schema")!="fixture-minute-v2":raise ValueError("freeze identity")
    rows={}
    for rec in records:
        v,a=utc(rec["valid"]),utc(rec["first_receipt"])
        if rec.get("station")!="WAWP" or rec.get("schema")!=freeze["schema"] or rec.get("era")!=freeze["era"] or rec.get("synthetic") is not True:raise ValueError("sensor identity")
        if not start<=v<=e or not v<=a<=c or v.second or v.microsecond:raise ValueError("late or invalid receipt")
        if v in rows:raise ValueError("duplicate or revision")
        f=rec.get("fields",{})
        if not all(number(f.get(k)) for k in ("T","Td","RH","QNH","WS","WD","RA")):raise ValueError("missing or invalid fields")
        if not (-50<=f["Td"]<=f["T"]<=65 and 0<=f["RH"]<=100 and 850<=f["QNH"]<=1100 and 0<=f["WS"]<=150 and 0<=f["WD"]<=360 and 0<=f["RA"]<=500):raise ValueError("range")
        rows[v]=rec
    if set(rows)!={start+timedelta(minutes=i) for i in range(65)}:raise ValueError("incomplete lookback")
    return rows
def issue(target,t,records,freeze,probabilities,inferred,sealed):
    target,t=slot(target,t);c,e=times(t)
    if freeze.get("status")!="synthetic_fixture_only" or freeze.get("target")!=target or freeze.get("feature_lag_minutes")!=3 or freeze.get("cutoff_minutes")!=2 or not isinstance(freeze.get("bundle_sha256"),str) or len(freeze["bundle_sha256"])!=64 or any(x not in "0123456789abcdef" for x in freeze["bundle_sha256"]):raise ValueError("freeze contract")
    base=dict(schema="wawp-synthetic-issue-v2",synthetic=True,target=target,issue=stamp(t),end=stamp(t+timedelta(minutes=TARGETS[target])),cutoff=stamp(c),feature_end=stamp(e),freeze_digest=digest(freeze))
    try:
        rows=window(t,records,freeze)
        if not c<=utc(inferred)<=utc(sealed)<t:raise ValueError("seal_deadline")
        if set(probabilities)!=set(NAMES) or any(not number(x) or not 0<=x<=1 for x in probabilities.values()):raise ValueError("probability")
    except (ValueError,KeyError,TypeError):
        return dict(base,status="missing_forecast",reason="invalid_input_or_deadline",probabilities=None)
    return dict(base,status="issued",inferred=stamp(inferred),sealed=stamp(sealed),input_digest=digest([rows[k] for k in sorted(rows)]),probabilities=probabilities)
def label_event(f,l,now):
    k,t=slot(f["target"],f["issue"]);end=t+timedelta(minutes=TARGETS[k])
    if utc(now)<end:raise ValueError("unmatured")
    if l.get("schema")!="wawp-synthetic-rain-v2" or l.get("source")!="synthetic_fixture" or l.get("station")!="WAWP" or l.get("unit")!="mm" or l.get("qc") is not True or l.get("target")!=k:raise ValueError("label provenance")
    if utc(l["start"])!=t or utc(l["end"])!=end or not end<=utc(l["received"])<=utc(now):raise ValueError("label chronology")
    v=l.get("rain_mm")
    if not number(v) or not 0<=v<=500:raise ValueError("rain")
    return int(v>=.5)
def ledger(schedule,forecasts,labels,now):
    now=utc(now);planned=[slot(k,t) for k,t in schedule]
    if len(planned)!=len(set(planned)):raise ValueError("duplicate planned slot")
    keys=set(planned);fs={};ls={}
    for row in forecasts:
        k=slot(row["target"],row["issue"])
        if k not in keys or k in fs or row.get("schema")!="wawp-synthetic-issue-v2" or row.get("synthetic") is not True or row.get("status") not in ("issued","missing_forecast"):raise ValueError("forecast identity")
        c,e=times(k[1])
        if utc(row["end"])!=k[1]+timedelta(minutes=TARGETS[k[0]]) or utc(row["cutoff"])!=c or utc(row["feature_end"])!=e:raise ValueError("interval contract")
        if row["status"]=="issued" and not c<=utc(row["inferred"])<=utc(row["sealed"])<k[1]:raise ValueError("bad seal")
        fs[k]=row
    for row in labels:
        k=slot(row["target"],row["start"])
        if k not in keys or k in ls:raise ValueError("label identity")
        ls[k]=row
    out=dict(expected=len(planned),not_due=0,absent_slot=0,abstained=0,pending_label=0,missing_label=0,matched=0)
    for k,t in planned:
        if now<t:out["not_due"]+=1;continue
        f=fs.get((k,t))
        if f is None:out["absent_slot"]+=1;continue
        if f["status"]!="issued":out["abstained"]+=1;continue
        if now<t+timedelta(minutes=TARGETS[k]):out["pending_label"]+=1;continue
        l=ls.get((k,t))
        if l is None:out["missing_label"]+=1;continue
        label_event(f,l,now);out["matched"]+=1
    assert sum(v for k,v in out.items() if k!="expected")==out["expected"]
    return out
def hybrid(t,records,freeze,nwp,required):
    """Synthetic contract only. Exact native hourly interval, fixed candidate lead 9–24h."""
    t=utc(t);slot("direct_hourly_60",t);c,_=times(t);window(t,records,freeze)
    if not required or len(set(required))!=len(required):raise ValueError("panel")
    groups={};seen=set()
    for row in nwp:
        m=row["model"];init=utc(row["init"])
        if m not in required:continue
        if init.hour not in (0,12) or init.minute or init.second or init.microsecond:raise ValueError("cycle grid")
        key=m,init
        if key in seen:raise ValueError("revision or duplicate")
        seen.add(key)
        if not timedelta(hours=9)<=t-init<=timedelta(hours=24):continue
        if row.get("synthetic") is not True or row.get("native_hourly") is not True or row.get("original_cycle") is not True or row.get("receipt_verified") is not True or row.get("qc") is not True or row.get("unit")!="mm":continue
        if utc(row["start"])!=t or utc(row["end"])!=t+timedelta(hours=1) or not init<=utc(row["first_receipt"])<=c:continue
        if not number(row.get("rain_mm")) or not 0<=row["rain_mm"]<=500:continue
        groups.setdefault(init,{})[m]=row["rain_mm"]
    eligible=[i for i,g in groups.items() if set(g)==set(required)]
    return {"status":"eligible","init":stamp(max(eligible))} if eligible else {"status":"missing_common_cycle"}
