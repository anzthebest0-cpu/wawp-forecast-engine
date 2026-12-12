"""H0 exact interval / availability contract. Synthetic preflight only."""
from datetime import datetime,timedelta,timezone
import math
UTC=timezone.utc
def utc(v):
    t=datetime.fromisoformat(v) if isinstance(v,str) else v
    if t.tzinfo is None:raise ValueError("timezone")
    return t.astimezone(UTC)
def join(issue,awos,nwp,required,mode="prospective"):
    """One exact 60-minute UTC-aligned target. No subhourly disaggregation.
    Inputs are normalized fixtures; real source adapters and receipt proof not implemented."""
    t=utc(issue);end=t+timedelta(hours=1)
    if t.minute or t.second or t.microsecond:raise ValueError("hourly NWP target only")
    if mode not in ("prospective","retrospective"):raise ValueError("mode")
    if utc(awos["issue"])!=t or utc(awos["latest_valid"])>t or utc(awos["received"])>t:raise ValueError("AWOS timing")
    if awos.get("qc") is not True:raise ValueError("AWOS QC")
    if mode=="prospective" and awos.get("receipt_verified") is not True:raise ValueError("AWOS receipt")
    groups={}
    for row in nwp:
        init=utc(row["init"])
        if init>t or utc(row["start"])!=t or utc(row["end"])!=end or row.get("original_cycle") is not True or row.get("unit")!="mm":continue
        if mode=="prospective":
            if row.get("receipt_verified") is not True or not row.get("received"):continue
            if not init<=utc(row["received"])<=t:continue
        if row.get("qc") is not True:continue
        m=row["model"]
        if m not in required:continue
        x=row["rain_mm"]
        if not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x) or x<0:continue
        g=groups.setdefault(init,{})
        if m in g:raise ValueError("duplicate model cycle")
        g[m]=float(x)
    eligible=[i for i,g in groups.items() if set(g)==set(required)]
    if not eligible:return {"status":"missing_common_cycle"}
    init=max(eligible)
    return {"status":"eligible","mode":mode,"init":init.isoformat(),"lead_hours":(t-init).total_seconds()/3600,
            "target_start":t.isoformat(),"target_end":end.isoformat(),"models":groups[init],
            "scientific_claim":"synthetic_join_only"}
