"""Synthetic joint temperature/dewpoint postprocessing candidate; no production imports."""
from datetime import timedelta
import math
from scripts.research_astra_clock_v2 import utc,number
def coherent(t,td):
    if not number(t) or not number(td) or not -50<=td<=t<=55:raise ValueError("raw T/Td")
    return t-td
def rh(t,td):
    coherent(t,td)
    return 100*math.exp(17.625*td/(243.04+td)-17.625*t/(243.04+t))
def fit(rows,issue,local_hour,lead_band):
    issue=utc(issue);past=[]
    for r in rows:
        if not utc(r["init"])<issue or not utc(r["valid"])<=utc(r["obs_receipt"])<=issue-timedelta(hours=1) or not utc(r["init"])<=utc(r["forecast_receipt"])<utc(r["valid"]):continue
        if utc(r["valid"])<=issue-timedelta(days=30,hours=1) or r["lead_band"]!=lead_band:continue
        x=coherent(r["T"],r["Td"]);y=coherent(r["obs_T"],r["obs_Td"])
        past.append((r["T"]-r["obs_T"],r["Td"]-r["obs_Td"],x-y,utc(r["valid"])))
    day=lambda x:(x[3]+timedelta(hours=8)).date()
    if len(past)<100 or len({day(x) for x in past})<15:return None
    q=[x for x in past if (x[3]+timedelta(hours=8)).hour==local_hour]
    active=len({day(x) for x in q})>=10
    if not active:q=past
    return dict(bias=[sum(x[i] for x in q)/len(q) for i in range(3)],local_hour_active=active,distinct_days=len({day(x) for x in q}))
def apply(t,td,f):
    d=coherent(t,td)
    if f is None:return None
    bt,bd,bdep=f["bias"];tc=max(-50,min(55,t-bt))
    cap=max(-50,min(tc,td-bd));dep=max(0,d-bdep);joint=max(-50,tc-dep)
    return {"cap":{"T":tc,"Td":cap,"RH":rh(tc,cap)},"depression":{"T":tc,"Td":joint,"RH":rh(tc,joint)},"active_local_hour":f["local_hour_active"]}
