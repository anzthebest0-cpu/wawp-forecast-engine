"""Bounded public historical provider diagnostic; no station observation access."""
import json,math,sys,time,urllib.parse,urllib.request,urllib.error
from datetime import datetime,timezone,timedelta
from pathlib import Path
from src.archive_single_runs import request_url,inspect_response,MAX_RESPONSE_BYTES
from src.model_acquisition import FIELDS
MODEL="GFS_GLOBAL"
UTC=timezone.utc
def inspect(body,run):
    data=json.loads(body);h=data.get("hourly",{});u=data.get("hourly_units",{});axis=h.get("time",[])
    if not isinstance(axis,list):raise ValueError("axis")
    n=len(axis);axis_ok=False
    try:
        times=[datetime.fromisoformat(t).replace(tzinfo=UTC) for t in axis]
        axis_ok=bool(times and times[0]==run and all(b-a==timedelta(hours=1) for a,b in zip(times,times[1:])))
    except (ValueError,TypeError):pass
    coverage={}
    for f,(_,unit) in FIELDS.items():
        x=h.get(f)
        good=lambda v:type(v) in (float,int) and math.isfinite(v)
        if not isinstance(x,list):coverage[f]={"present":False,"nonnull":0,"eligible_leads_12_96":0};continue
        coverage[f]=dict(present=True,aligned=len(x)==n,nonnull=sum(good(v) for v in x),eligible_leads_12_96=sum(good(v) for v in x[12:97]),unit_matches=u.get(f)==unit)
    try:inspect_response(body,MODEL,run);validation="accepted"
    except (ValueError,KeyError,TypeError) as e:
        reason=str(e)
        validation=reason if reason in ("insufficient primary data","primary parameter unit mismatch","unexpected forecast horizon","axis does not resolve to requested initialization","provider error or non-UTC response") else "other_validation_rejection"
    return dict(hours_returned=n,axis_matches_init=axis_ok,coverage=coverage,validation=validation)
def run(out):
    target=datetime(2026,12,12,12,tzinfo=UTC);control=target-timedelta(days=1)
    results={}
    for label,init,short in (("failed_cycle_original_request",target,False),("failed_cycle_97hour_diagnostic",target,True),("earlier_cycle_control",control,False)):
        url=request_url(MODEL,init)
        if short:
            z=urllib.parse.urlsplit(url);q=dict(urllib.parse.parse_qsl(z.query));q["forecast_hours"]="97";url=urllib.parse.urlunsplit((z.scheme,z.netloc,z.path,urllib.parse.urlencode(q),z.fragment))
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"wawp-single-run-archive/1.0"})
            with urllib.request.urlopen(req,timeout=35) as resp:
                body=resp.read(MAX_RESPONSE_BYTES+1)
            if len(body)>MAX_RESPONSE_BYTES:raise ValueError("response cap")
            results[label]=dict(http=200,**inspect(body,init))
        except urllib.error.HTTPError as e:
            results[label]={"http":e.code}
            if e.code==429:break
        except (ValueError,KeyError,TypeError,OSError) as e:results[label]={"error_class":type(e).__name__}
        time.sleep(2)
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(status="public_archived_probe_only",results=results,requests_attempted=len(results),no_forecast_values_retained=True,limits=["Later archive response cannot reconstruct availability at original issue","Short request is diagnostic only; no production changes","No extra retries or fallback model"],),indent=2)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]))
