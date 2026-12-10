"""Read-only full WAWP minute archive QC. Aggregate results only."""
from __future__ import annotations
import argparse, collections, datetime as dt, hashlib, json, math, re, sqlite3, subprocess
from pathlib import Path

START=dt.date(2021,6,7)
END=dt.date(2026,11,23)
DAY=re.compile(r"000OneMinute\.(\d{8})\.dat")
HOUR=re.compile(r"000HLY\.(\d{6})\.dat")
CHECKPOINT_SHA="96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa"
LOCATION="Bandara_Sangia_Ni_Bandera"
COLUMNS="STN YYYYMMDD GG MM WS WD WGS WGD TEMP DEWP RH QNH DA RA SOL".split()
FIELDS={"WS":(4,1,0,150),"WD":(5,1,0,360),"WGS":(6,1,0,200),"WGD":(7,1,0,360),"T":(8,10,-50,65),"Td":(9,10,-80,65),"RH":(10,1,0,100),"QNH":(11,10,850,1100),"RA":(13,10,0,500),"SOL":(14,1,0,1600)}

def days():
    return [START+dt.timedelta(days=i) for i in range((END-START).days+1)]

def number(token,scale,lo,hi):
    if re.fullmatch(r"/+",token): return None,"missing"
    try: val=float(token)/scale
    except ValueError: return None,"invalid"
    if not math.isfinite(val) or not lo<=val<=hi: return None,"invalid"
    return val,"valid"

def read_day(path,day):
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines)<4: return {},{"bad_header":1},"unreadable",False
    header=lines[0].strip()
    station=header.split()[-1] if header.split() else "unknown"
    # Legacy headers may label direction as kt; preserve that ambiguity.
    layout=lines[1].split()==COLUMNS
    if not layout: return {},{"bad_header":1},"unknown_layout",False
    ids=lines[2].split()[1:]
    units=lines[3].split()
    era=station+"|"+",".join(ids)+"|"+",".join(units)
    if station!="WAWP":
        return {},{"non_WAWP_header":1},era,False
    groups=collections.defaultdict(list)
    q=collections.Counter()
    for line in lines[4:]:
        if not line.strip(): continue
        q["raw_rows"]+=1
        parts=line.split()
        if len(parts)!=15:
            q["malformed_rows"]+=1;continue
        try:
            hh,mm=int(parts[2]),int(parts[3])
            if parts[0]!="000" or parts[1]!=day.strftime("%Y%m%d") or not 0<=hh<24 or not 0<=mm<60: raise ValueError()
        except ValueError:
            q["wrong_station_date_or_time"]+=1;continue
        groups[hh*60+mm].append(tuple(parts))
    q["unique_timestamp_count"]=len(groups)
    q["missing_timestamp_count"]=1440-len(groups)
    out={}
    for minute,group in groups.items():
        q["extra_duplicate_rows"]+=len(group)-1
        if len(set(group))>1:
            q["conflicting_timestamps"]+=1;continue
        row={}
        for field,(index,scale,lo,hi) in FIELDS.items():
            val,kind=number(group[0][index],scale,lo,hi)
            q[field+"_"+kind]+=1
            row[field]=val
        if row["T"] is not None and row["Td"] is not None and row["Td"]>row["T"]:
            q["dewpoint_above_temperature"]+=1
            row["T"]=row["Td"]=None
        if row["WGS"] is not None and row["WGS"]>0: q["positive_gust"]+=1
        out[minute]=row
    q["retained_timestamps"]=len(out)
    return out,dict(q),era,True

def original_hourly(path):
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines)<4 or lines[0].strip()!="Hourly Report for WAWP": raise ValueError("unverified hourly header")
    expected="STN YYYYMMDD GG QFE36 QFF36 TEMP36 DEWP36 RH36 WD36 WS36 WD36 WS36 RA36".split()
    if lines[1].split()!=expected or lines[2].split()[1:]!=["10","10","60","60"]: raise ValueError("unverified hourly column or wind layout")
    match=HOUR.fullmatch(path.name);out={}
    for line in lines[4:]:
        if not line.strip():continue
        p=line.split()
        if len(p)!=13 or p[0]!="000" or p[1][:6]!=match[1]: raise ValueError("invalid hourly row")
        t=dt.datetime.strptime(p[1]+p[2].zfill(2),"%Y%m%d%H")
        if t in out: raise ValueError("duplicate hourly timestamp")
        out[t]=number(p[12],10,0,500)[0]
    return out

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def checkpoint_rain(path):
    if sha(path)!=CHECKPOINT_SHA: raise ValueError("checkpoint SHA256 mismatch")
    db=path.parent/"research-only.db"
    subprocess.run(["zstd","-d","--no-progress",str(path),"-o",str(db)],check=True,stdout=subprocess.DEVNULL)
    try:
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as conn:
            if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]: raise ValueError("checkpoint integrity failed")
            result={}
            for raw,val in conn.execute("SELECT obs_time,rain_1h FROM awos_observations WHERE location=? ORDER BY obs_time",(LOCATION,)):
                t=dt.datetime.fromisoformat(raw)
                if t.tzinfo is not None or t.minute or t.second or t.microsecond or t in result: raise ValueError("checkpoint timestamp contract")
                result[t]=number(str(val),1,0,500)[0] if val is not None else None
            return result
    finally: db.unlink(missing_ok=True)

def index(folder,regex):
    result={}
    for p in folder.iterdir():
        m=regex.fullmatch(p.name)
        if m:
            if not p.is_file() or p.is_symlink():raise ValueError("unsafe source path")
            result[m[1]]=p
    return result

def audit(drive,release,checkpoint):
    dm,rm=index(drive,DAY),index(release,DAY)
    dh,rh=index(drive,HOUR),index(release,HOUR)
    all_months={**rh,**dh}
    # Authoritative original monthly file takes precedence; never fill a gap
    # inside its nominal month from the checkpoint.
    hourly=checkpoint_rain(checkpoint)
    orig={}
    for key,p in all_months.items():
        orig.update(original_hourly(p))
    overlap=collections.Counter()
    for t,v in orig.items():
        if t in hourly and hourly[t] is not None and v is not None:
            overlap["compared"]+=1
            overlap["matched"]+=int(abs(v-hourly[t])<=0.05)
    hourly={t:(v,"checkpoint_legacy") for t,v in hourly.items() if t.strftime("%Y%m") not in all_months}
    hourly.update({t:(v,"original_hourly") for t,v in orig.items()})
    monthly=collections.defaultdict(collections.Counter)
    era_counts=collections.defaultdict(collections.Counter)
    total=collections.Counter()
    previous={}
    for day in days():
        key=day.strftime("%Y%m%d");month=key[:6];c=collections.Counter(expected_days=1,expected_minutes=1440)
        p=dm.get(key) or rm.get(key)
        if p is None:
            c["missing_files"]+=1;previous={}
        else:
            c["available_files"]+=1
            c["drive_files" if key in dm else "release_only_files"]+=1
            if key in dm and key in rm:
                c["overlap_files"]+=1
                if sha(dm[key])!=sha(rm[key]):
                    c["conflicting_source_files"]+=1
                    monthly[month].update(c);total.update(c);previous={};continue
            try:
                row,q,era,accepted=read_day(p,day)
            except UnicodeError:
                row,q,era,accepted={},{"bad_encoding":1},"bad_encoding",False
            c.update(q)
            c["accepted_headers"]+=int(accepted)
            c["withheld_headers"]+=int(not accepted)
            era_counts[era].update({"files":1,"retained_timestamps":len(row)})
            if accepted:
                for hh in range(24):
                    t=dt.datetime.combine(day,dt.time(hh)); minute=hh*60
                    current=row.get(minute,{})
                    rain=current.get("RA")
                    obs=hourly.get(t)
                    if rain is not None and obs and obs[0] is not None:
                        label=obs[1];c[label+"_rain_pairs"]+=1
                        c[label+"_rain_matches"]+=int(abs(rain-obs[0])<=0.05)
                        c[label+"_wet_pairs"]+=int(obs[0]>=1.5)
                    def get(offset):
                        k=minute-offset
                        return row.get(k,{}) if k>=0 else previous.get(k+1440,{})
                    def valid(fields,offset):
                        old=get(offset)
                        return all(current.get(f) is not None and old.get(f) is not None for f in fields)
                    support=[
                        valid(["T"],30),valid(["QNH"],60),valid(["WS"],15),
                        valid(["WS","WD"],15) and current["WS"]>0 and get(15)["WS"]>0,
                        valid(["RH"],30),valid(["T","Td"],30)]
                    for name,ok in zip(("T30","QNH60","WS15","WD15","RH30","spread30"),support):
                        c["endpoint_"+name]+=int(ok)
                    c["all_six_endpoints"]+=int(all(support))
                    c["continuous_61_timestamp_window"]+=int(all(bool(get(i)) for i in range(61)))
                    if obs and obs[0] is not None: c["hourly_rain_available"]+=1
            previous=row if accepted else {}
        monthly[month].update(c);total.update(c)
    return {"schema":"wawp-minute-research-qc-v1","status":"research_only_no_promotion","period_utc":[str(START),str(END)],"counts":dict(total),"monthly":{k:dict(v) for k,v in monthly.items()},"header_groups":{k:dict(v) for k,v in era_counts.items()},"original_checkpoint_rain_overlap":dict(overlap),"notes":["Non-WAWP headers and conflicting source files withheld; legacy direction units not certified.","Minute rain rolling hour snapshot never summed. Checkpoint legacy rain compared separately.","Counts are observation availability, not validated forecast skill; no event fitting."]}

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","checkpoint","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args(); result=audit(a.drive,a.release,a.checkpoint)
    if result["counts"].get("available_files",0)<1900:raise ValueError("archive inventory below expected 1900 days")
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"schema":result["schema"],"counts":result["counts"],"original_checkpoint_rain_overlap":result["original_checkpoint_rain_overlap"],"header_group_count":len(result["header_groups"])}),flush=True)

if __name__=="__main__":main()
