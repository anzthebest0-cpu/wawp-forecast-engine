"""Phase 5R3A: QNH harmonics, frozen references and matched event tendencies."""
from __future__ import annotations
import argparse,collections as co,datetime as dt,json,math,statistics as st,random
from pathlib import Path
from scripts.audit_full_minute_archive import DAY,days,index,read_day,sha,checkpoint_rain,original_hourly
from scripts.reconcile_hourly_originals import reconcile
from scripts.audit_minute_rain_reconstruction import inspect
H=dt.timedelta(hours=1);M=dt.timedelta(minutes=1);WITA=8*H
WINDOWS=(15,30,60,120)
LEADS=(0,15,30,60)
MIN_DAYS=20
SEED=20261211

def basis(minute):
    a=2*math.pi*(minute%1440)/1440
    return (math.cos(a),math.sin(a),math.cos(2*a),math.sin(2*a))

def solve(a,b):
    m=[list(r)+[v] for r,v in zip(a,b)];n=len(b)
    for i in range(n):
        j=max(range(i,n),key=lambda k:abs(m[k][i]))
        if abs(m[j][i])<1e-10:return None
        m[i],m[j]=m[j],m[i];v=m[i][i];m[i]=[x/v for x in m[i]]
        for j in range(n):
            if j!=i:
                v=m[j][i];m[j]=[x-v*y for x,y in zip(m[j],m[i])]
    return [r[-1] for r in m]

def fit_daily(rows):
    # Daily intercept removed analytically, including in the basis; use balanced
    # days with at least 20 hourly samples and all four 6-hour sectors.
    if len(rows)<20 or len({m//360 for m,_ in rows})<4:return None
    x=[basis(m) for m,_ in rows];y=[v for _,v in rows]
    means=[st.mean(r[i] for r in x) for i in range(4)];ym=st.mean(y)
    xc=[[r[i]-means[i] for i in range(4)] for r in x]
    yc=[v-ym for v in y]
    a=[[sum(r[i]*r[j] for r in xc) for j in range(4)] for i in range(4)]
    b=[sum(r[i]*v for r,v in zip(xc,yc)) for i in range(4)]
    return solve(a,b)

def fit_reference(daily):
    bins=co.defaultdict(list)
    for day,era,b in daily:
        for month in (day.month,0):bins[(era,month)].append(b)
        for month in (day.month,0):bins[("pooled",month)].append(b)
    return {k:([st.mean(v[i] for v in rr) for i in range(4)],len(rr)) for k,rr in bins.items() if len(rr)>=MIN_DAYS}

def expected_change(b,minute,w):
    return sum(v*(x-y) for v,x,y in zip(b,basis(minute),basis(minute-w)))

def describe(b):
    return {"S1_amplitude_hPa":math.hypot(*b[:2]),"S2_amplitude_hPa":math.hypot(*b[2:]),
            "S1_peak_WITA_hour":(math.atan2(b[1],b[0])%(2*math.pi))*24/(2*math.pi),
            "S2_first_peak_WITA_hour":(math.atan2(b[3],b[2])%(2*math.pi))*12/(2*math.pi)}

def collect(drive,release,checkpoint):
    dm,rm=index(drive,DAY),index(release,DAY)
    months,recon,all_original=reconcile(drive,release)
    base=checkpoint_rain(checkpoint)
    hourly={t:(v,"checkpoint_legacy") for t,v in base.items() if t.strftime("%Y%m") not in all_original}
    for p in months.values():hourly.update({t:(v,"original_hourly") for t,v in original_hourly(p).items()})
    daily=[];issues=[];qc=co.Counter()
    # Three prior hours of observations, plus following day for hour-ending
    # midnight reconstruction. Process only the current day, bounded memory.
    def read(day):
        k=day.strftime("%Y%m%d");p=dm.get(k) or rm.get(k)
        if not p or (k in dm and k in rm and sha(dm[k])!=sha(rm[k])):return {},None
        try:r,_,e,ok=read_day(p,day)
        except UnicodeError:return {},None
        units=e.split("|")[-1].split(",")
        return (r,e) if ok and len(units)==11 and units[7]=="hPa" and units[9]=="mm" else ({},None)
    archive=days();prev,pe={},None;cur,ce=read(archive[0])
    for i,day in enumerate(archive):
        nxt,ne=read(archive[i+1]) if i+1<len(archive) else ({},None)
        if ce is None:qc["unavailable_days"]+=1
        else:
            qc["accepted_days"]+=1
            start=dt.datetime.combine(day,dt.time())
            def get(m,f):
                if m<0:return prev.get(m+1440,{}).get(f) if pe==ce else None
                if m>=1440:return nxt.get(m-1440,{}).get(f) if ne==ce else None
                return cur.get(m,{}).get(f)
            # Daily harmonics are fit on UTC-day samples in local clock phase.
            # No future-day observations enter the frozen development reference.
            vals=[((m+480)%1440,get(m,"QNH")) for m in range(0,1440,60) if get(m,"QNH") is not None]
            b=fit_daily(vals)
            if b is not None:daily.append((day,ce,b))
            else:qc["harmonic_day_insufficient"]+=1
            def record(t,m,kind,source,label,lead):
                # t = issue timestamp; all QNH endpoints at or before t.
                p=get(m,"QNH")
                if p is None:return
                local=t+WITA
                for w in WINDOWS:
                    old=get(m-w,"QNH")
                    if old is not None:
                        issues.append((kind,source,ce,local.date(),local.hour*60+local.minute,lead,w,label,p-old))
            for end in range(60,1441,60):
                t=start+end*M
                v,src=hourly.get(t,(None,None));p,ps=hourly.get(t-H,(None,None));pp,pps=hourly.get(t-2*H,(None,None))
                if v is None or p is None or pp is None or len({src,ps,pps})!=1:continue
                if not all(get(end-k*60,"RA") is not None and abs(get(end-k*60,"RA")-x)<=.05 for k,x in enumerate((v,p,pp))):continue
                # Common dry antecedent: two preceding zero hourly intervals.
                if p!=0 or pp!=0:continue
                if v==0 or v>=1.5:
                    # Hourly issue at preceding boundary; no future QNH endpoints.
                    record(t-H,end-60,"hourly_ge1.5",src,int(v>=1.5),0)
                # Candidate onset: complete validated interval; positive >=1.5 mm
                # event or entirely dry control. Use fixed 15-minute clock bins,
                # controls at all four bin starts; event at first positive bin start.
                _,inc=inspect([get(end+j,"RA") for j in range(-60,1)],v,p)
                if inc is None or (0<v<1.5):continue
                if v>=1.5:
                    b0=next(j for j in range(4) if sum(inc[j*15:(j+1)*15])>0)
                    candidates=[(b0,1)]
                else:candidates=[(j,0) for j in range(4)]
                for j,label in candidates:
                    for lead in LEADS:
                        m=end-60+15*j-lead
                        record(start+m*M,m,"experimental_first_wet_15min_bin_ge1.5_hour",src,label,lead)
        prev,pe,cur,ce=cur,ce,nxt,ne
    return daily,issues,dict(qc),recon,sorted(all_original-set(months))

def evaluate(daily,issues,mode,train_years,eval_years):
    ref=fit_reference([(d,e,b) for d,e,b in daily if d.year in train_years])
    residual=co.defaultdict(list);strata=co.defaultdict(lambda:[[],[]]);support=co.Counter()
    for kind,src,era,day,minute,lead,w,y,raw in issues:
        if day.year not in eval_years:continue
        group=(kind,src,str(day.year),str(lead),str(w))
        era_key=era if mode=="same_header" else "pooled"
        hit=ref.get((era_key,day.month)) or ref.get((era_key,0))
        if hit is None:support["unavailable_reference"]+=1;continue
        b,n=hit;adj=raw-expected_change(b,minute,w)
        support["eligible"]+=1
        # Match exactly within year-month, clock minute, header and provenance.
        k=group+(era,day.month,minute)
        strata[k][y].append((day,raw,adj))
    for k,(controls,events) in strata.items():
        if len({r[0] for r in controls})<5:continue
        for d,raw,adj in events:
            cc=[r for r in controls if r[0]!=d]
            if len({r[0] for r in cc})<5:continue
            rr=[x[1] for x in cc];aa=[x[2] for x in cc]
            rank=lambda a,v:(sum(x<v-1e-9 for x in a)+.5*sum(abs(x-v)<=1e-9 for x in a))/len(a)
            residual[k[:5]].append((d,raw-st.median(rr),adj-st.median(aa),rank(rr,raw),rank(aa,adj)))
    out={}
    for k,v in sorted(residual.items()):
        n=len(v);out["|".join(k)]={"events":n,"event_days":len({r[0] for r in v}),
            "median_raw_minus_matched_hPa":st.median(r[1] for r in v),
            "median_residual_minus_matched_hPa":st.median(r[2] for r in v),
            "raw_conditional_rank":st.mean(r[3] for r in v),"residual_conditional_rank":st.mean(r[4] for r in v),
            "note":"Exact clock matching subtracts the same tide from event and controls; ranks should be invariant."}
    # Independent dry controls: assess expected tide removal in actual evaluation
    # QNH changes on common samples; no use of future outcomes to fit references.
    errors=co.defaultdict(lambda:[0,0.,0.])
    for kind,src,era,day,minute,lead,w,y,raw in issues:
        if kind!="hourly_ge1.5" or y or day.year not in eval_years:continue
        hit=ref.get((era if mode=="same_header" else "pooled",day.month)) or ref.get((era if mode=="same_header" else "pooled",0))
        if hit:
            a=errors[(day.year,w)];a[0]+=1;a[1]+=raw**2;a[2]+=(raw-expected_change(hit[0],minute,w))**2
    return {"train_years":train_years,"eval_years":eval_years,"reference_mode":mode,
            "references":[{"header":k[0],"month":k[1],"days":v[1],**describe(v[0])} for k,v in sorted(ref.items()) if (k[0]=="pooled")== (mode=="pooled")],
            "support":dict(support),"matched":out,
            "dry_control_rmse":{f"{y}|{w}":{"n":v[0],"raw_hPa":math.sqrt(v[1]/v[0]),"residual_hPa":math.sqrt(v[2]/v[0])} for (y,w),v in sorted(errors.items())}}

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();daily,issues,qc,recon,quarantine=collect(a.drive,a.release,a.checkpoint)
    if qc.get("accepted_days",0)<1900:raise ValueError("insufficient archive coverage")
    r={"schema":"wawp-phase5r3a-pressure-tides-v1","status":"exploratory_no_promotion","qc":qc,"daily_harmonic_days":len(daily),
       "hourly_reconciliation":recon,"quarantined_months":quarantine,
       "experiments":{"pooled_2021_24":evaluate(daily,issues,"pooled",[2021,2022,2023,2024],[2025,2026]),
                      "same_header_2025":evaluate(daily,issues,"same_header",[2025],[2026])},
       "notes":["Fit S1/S2 daily with intercept removed, equally weighted daily coefficients; at least 20 hourly QNH values and all four 6-hour sectors. Fit reference only on declared historical years; month-specific then annual fallback, >=20 days.",
                "QNH is reduced aviation pressure, not direct surface pressure or QFF. Harmonic fit includes wet and dry days and can contain non-tidal signals; descriptive only.",
                "Minute labels reconstructed retrospectively with full hourly QC; experimental first positive 15-minute bin, conditioned on >=1.5 mm total hour and two preceding dry hours. Not a real-time prediction or independently verified onset.",
                "All QNH endpoints precede or equal issue time. Matching within header, source, local year-month and exact clock minute, >=5 distinct other control dates. Clock matching makes deterministic tide subtraction rank-invariant; evaluate dry-control RMSE separately.",
                "2026 has been repeatedly inspected. No confirmatory skill claims, no new predictive model, no raw observations published. No coast-normal wind or cold-pool attribution yet."]}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="experiments"}),flush=True)
    for k,v in r["experiments"].items():
        print(json.dumps({"experiment":k,**{f:x for f,x in v.items() if f!="matched"}},allow_nan=False),flush=True)
        for g,x in v["matched"].items():print(json.dumps({"experiment":k,"matched_group":g,**x},allow_nan=False),flush=True)
if __name__=="__main__":main()
