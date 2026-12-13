"""Offline Hour30 research kernel. Declared receipts are NOT trusted-time proof.
No network, persistence, signing, scheduler or operational entry point.
"""
from datetime import datetime, timedelta, timezone
import math

CORE = ('CMA_GRAPES_GLOBAL','ECMWF_HRES','ECMWF_IFS_9KM','GFS_GLOBAL',
        'ICON_SEAMLESS','METEOFRANCE_ARPEGE_WORLD','UKMO_GLOBAL_10KM')
H = timedelta(hours=1)
LOCAL = timezone(timedelta(hours=8))

def utc(x):
    t = datetime.fromisoformat(x) if isinstance(x,str) else x
    if not isinstance(t,datetime) or t.tzinfo is None or t.utcoffset()!=timedelta(0):
        raise ValueError('explicit UTC required')
    return t.astimezone(timezone.utc)

def cycle(x):
    t=utc(x)
    if t.hour not in (0,12) or t.minute or t.second or t.microsecond: raise ValueError('cycle')
    return t

def temp(x):
    return type(x) in (int,float) and math.isfinite(x) and -10<=x<=55

def family(values):
    if set(values)!=set(CORE) or not all(temp(x) for x in values.values()): raise ValueError('seven-core temperature')
    return math.fsum(values[m]*(0.5 if m.startswith('ECMWF_') else 1) for m in CORE)/6

def band(lead):
    if type(lead) is not int or not 12<=lead<=96: raise ValueError('lead')
    return next((a,b) for a,b in ((12,24),(25,48),(49,72),(73,96)) if a<=lead<=b)

def fit(rows, init, lead):
    init=cycle(init); lo,hi=band(lead); cutoff=init-H
    target_hour=(init+lead*H).astimezone(LOCAL).hour
    eligible=[]; seen=set()
    for r in rows:
        i=cycle(r['init']); l=r['lead']; band(l); v=i+l*H
        if (i,l) in seen: raise ValueError('duplicate training slot')
        seen.add((i,l))
        if not lo<=l<=hi or not i<init or not cutoff-30*24*H<v<=cutoff: continue
        issue=utc(r['forecast_receipt']); receipt=utc(r['label_receipt'])
        if not i+8*H<=issue<=i+8*H+timedelta(minutes=20) or not issue<v<=receipt<=cutoff: continue
        if r.get('qc') is not True or not temp(r['obs']): continue
        try: raw=family(r['members'])
        except (TypeError,ValueError): continue
        local=v.astimezone(LOCAL)
        eligible.append((local.date(),local.hour,raw-r['obs']))
    return bias_from_eligible(eligible,target_hour)

def bias_from_eligible(eligible,target_hour):
    """Shared arithmetic only; caller must separately establish eligibility."""
    if len(eligible)<100 or len({x[0] for x in eligible})<15: return None
    cell=[x for x in eligible if x[1]==target_hour]
    active=len({x[0] for x in cell})>=10
    selected=cell if active else eligible
    return {'bias_c':math.fsum(x[2] for x in selected)/len(selected),
            'hour_active':active,'n':len(selected),'days':len({x[0] for x in selected})}

def evaluate_cycle(init, issue, members_by_lead, rows):
    """Return every scheduled slot, including abstentions. Offline calculations only."""
    init=cycle(init); issue=utc(issue); rows=list(rows)
    on_time=init+8*H<=issue<=init+8*H+timedelta(minutes=20)
    out=[]
    for lead in range(12,97):
        r={'init':init.isoformat(),'lead':lead,'valid':(init+lead*H).isoformat(),
           'status':'abstained','raw':None,'candidate':None}
        if not on_time: r['reason']='issue_window'
        else:
            try: raw=family(members_by_lead.get(lead,{}))
            except (TypeError,ValueError): r['reason']='missing_or_invalid_core'
            else:
                f=fit(rows,init,lead)
                if f is None: r['reason']='insufficient_training'
                else: r.update(status='offline_candidate',raw=raw,candidate=max(-50,min(55,raw-f['bias_c'])),fit=f)
        out.append(r)
    return out

def selftest():
    init=cycle('2026-12-13T12:00:00+00:00'); rows=[]
    for d in range(3,25):
        i=init-d*24*H
        for l in range(12,25):
            rows.append({'init':i,'lead':l,'forecast_receipt':i+8*H,'label_receipt':i+l*H,
                         'members':dict.fromkeys(CORE,30.),'obs':29.,'qc':True})
    current={l:dict.fromkeys(CORE,31.) for l in range(12,97)}
    result=evaluate_cycle(init,init+8*H,current,rows)
    assert len(result)==85 and result[0]['candidate']==30 and result[0]['fit']['hour_active']
    assert result[13]['reason']=='insufficient_training'
    assert all(r['reason']=='issue_window' for r in evaluate_cycle(init,init+9*H,current,rows))
    del current[12]['GFS_GLOBAL']; assert evaluate_cycle(init,init+8*H,current,rows)[0]['reason']=='missing_or_invalid_core'
    late=[dict(r,label_receipt=init) for r in rows]; assert fit(late,init,12) is None
    try: fit(rows+[rows[0]],init,12)
    except ValueError: pass
    else: raise AssertionError('duplicate accepted')
    assert family(dict.fromkeys(CORE,30.))==30.
    print('7 offline contract assertions passed; no live validation')

if __name__=='__main__': selftest()
