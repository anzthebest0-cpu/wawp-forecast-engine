"""TITAN research-only prospective scenario ledger (stdlib, no network).

No hazard probabilities, alert dispatch, production writes, or inferred rain totals.
Issued scenarios are immutable. AWOS snapshots are contextual observations;
complete hourly gauge records are the only quantitative outcome labels.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
SCHEMA = 'wawp-scenario-shadow-v1'
AWOS_FIELDS = ('temperature_c','dewpoint_c','wind_speed_kt','wind_direction_deg','gust_kt',
               'relative_humidity_pct','rain_current_hour_mm')
MODEL_FIELDS = ('temperature_c','dewpoint_c','wind_speed_kt','wind_direction_deg')


def utc(value):
    if not isinstance(value, str): raise ValueError('timestamp must be ISO UTC')
    d = datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None or d.utcoffset() != timedelta(0): raise ValueError('timestamp must be UTC')
    return d


def stamp(d):
    return d.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00','Z')


def now(): return datetime.now(UTC).replace(microsecond=0)


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(obj): return hashlib.sha256(canonical(obj).encode()).hexdigest()


def number(v,lo=-math.inf,hi=math.inf):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and lo<=v<=hi


def validate_scenario(s):
    if s.get('schema')!=SCHEMA or s.get('station')!='WAWP' or s.get('research_only') is not True:
        raise ValueError('scenario contract')
    issue=utc(s['issued_at_utc']);init=utc(s['model_init_utc']);received=utc(s['model_received_at_utc'])
    if not init<=received<=issue or issue-init>timedelta(hours=24):raise ValueError('forecast chronology')
    if s.get('model')!='GFS 0.25 native' or len(s['windows'])!=4:raise ValueError('model/windows')
    anchor=utc(s['windows'][0]['start_utc'])
    if not issue<=anchor<issue+timedelta(hours=3) or anchor.minute or anchor.second or anchor.hour%3:
        raise ValueError('first complete 3h interval')
    previous=anchor
    for w in s['windows']:
        a,b=utc(w['start_utc']),utc(w['end_utc'])
        if a!=previous or b-a!=timedelta(hours=3):raise ValueError('discontinuous window')
        previous=b
        if utc(w['available_proxy_utc'])>issue or utc(w['available_proxy_utc'])<init:raise ValueError('future forecast publication')
        if not number(w.get('qpf_center_mm'),0,500) or not number(w.get('qpf_local_max_mm'),0,500) or w['qpf_local_max_mm']+1e-6<w['qpf_center_mm']:
            raise ValueError('QPF')
        if w.get('expected_rain_occurrence')!=('wet' if w['qpf_center_mm']>=0.1 else 'dry'):raise ValueError('occurrence definition')
        for k,(lo,hi) in {'pwat_mm':(0,100),'rh700_pct':(0,120),'q850_gkg':(0,30),'cape_jkg':(0,10000),'mfc850_micro':(-100,100)}.items():
            if w.get(k) is not None and not number(w[k],lo,hi):raise ValueError(k)
        for k,(lo,hi) in {'temperature_c':(-50,65),'dewpoint_c':(-80,65),'wind_speed_kt':(0,200),'wind_direction_deg':(0,360)}.items():
            if w.get(k) is not None and not number(w[k],lo,hi):raise ValueError(k)
    # Freeze identity on the entire issued payload, excluding its own digest.
    if s.get('scenario_id')!=digest({k:v for k,v in s.items() if k!='scenario_id'}):raise ValueError('scenario digest')
    return s


def build_scenario(issue,init,received,windows,provenance):
    s={'schema':SCHEMA,'station':'WAWP','research_only':True,'issued_at_utc':stamp(issue),
       'model':'GFS 0.25 native','model_init_utc':stamp(init),'model_received_at_utc':stamp(received),
       'occurrence_definition':'center 3h model QPF >= 0.1 mm; descriptive, not heavy-rain probability',
       'windows':windows,'provenance':provenance}
    s['scenario_id']=digest(s);return validate_scenario(s)


def awos_snapshot(raw,ingested):
    """Validate authorized normalized feed; do not interpret source current-hour rain as total."""
    if raw.get('schema')!='titan-local-awos-v1' or raw.get('station')!='WAWP' or raw.get('source')!='AWOSnet' or raw.get('units_confirmed') is not True or raw.get('timestamp_basis')!='confirmed_display_clock_utc':
        raise ValueError('AWOS schema/units/UTC')
    at=utc(raw['observed_at_utc']);received=utc(raw['retrieved_at_utc'])
    if not at<=received<=ingested or received-at>timedelta(minutes=5):raise ValueError('AWOS timing')
    values={}
    ranges={'temperature_c':(-50,65),'dewpoint_c':(-80,65),'wind_speed_kt':(0,200),'wind_direction_deg':(0,360),'gust_kt':(0,250),'relative_humidity_pct':(0,100),'rain_current_hour_mm':(0,500)}
    for k in AWOS_FIELDS:
        v=raw.get(k)
        if v is not None and not number(v,*ranges[k]):raise ValueError('AWOS '+k)
        values[k]=v
    if values['temperature_c'] is not None and values['dewpoint_c'] is not None and values['dewpoint_c']>values['temperature_c']+.5:raise ValueError('AWOS dewpoint')
    if raw.get('wind_reference')!='true' or not values['wind_speed_kt']:values['wind_direction_deg']=None
    if all(v is None for v in values.values()):raise ValueError('empty AWOS')
    return {'source':'AWOSnet authorized normalized feed','station':'WAWP','observed_at_utc':stamp(at),'source_received_at_utc':stamp(received),'ingested_at_utc':stamp(ingested),'values':values,'rain_semantics':'partial source current-hour accumulation; never sum or use as completed hourly label'}


def satellite_snapshot(s,ingested):
    if s.get('source')!='Himawari AHI B13' or s.get('station')!='WAWP':raise ValueError('satellite identity')
    at=utc(s['scan_utc']);pub=utc(s['available_proxy_utc']);got=utc(s['received_at_utc'])
    if not at<=pub<=got<=ingested:raise ValueError('satellite timing')
    for k,lo,hi in [('cold_fraction50',0,1),('cold_distance100_km',0,100),('min_bt25_K',150,350),('bt_cooling30_p10_K',-200,200)]:
        if s.get(k) is not None and not number(s[k],lo,hi):raise ValueError('satellite '+k)
    if s.get('cold_fraction50') is None:raise ValueError('no numerical satellite')
    return {**s,'ingested_at_utc':stamp(ingested),'interpretation':'Cloud-top evidence only; does not verify local rain or NWP upper-air moisture.'}


class Ledger:
    def __init__(self,path):
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript('''CREATE TABLE IF NOT EXISTS scenario (id TEXT PRIMARY KEY, issued TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS obs (kind TEXT NOT NULL, observed TEXT NOT NULL, source_received TEXT NOT NULL, ingested TEXT NOT NULL, hash TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind,observed,hash));
        CREATE TABLE IF NOT EXISTS hourly (end_utc TEXT PRIMARY KEY, rain_mm REAL NOT NULL, received TEXT NOT NULL, source TEXT NOT NULL, file_sha256 TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS judgement (scenario_id TEXT NOT NULL, stage TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(scenario_id,stage));
        CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, time_utc TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL);''')

    def issue(self,s):
        validate_scenario(s);p=canonical(s);existing=self.db.execute('SELECT payload FROM scenario WHERE id=?',(s['scenario_id'],)).fetchone()
        if existing and existing[0]!=p:raise ValueError('scenario mutation')
        with self.db:self.db.execute('INSERT OR IGNORE INTO scenario VALUES(?,?,?)',(s['scenario_id'],s['issued_at_utc'],p))

    def observe(self,kind,s):
        if kind not in ('awos','satellite'):raise ValueError('kind')
        t=s['observed_at_utc'] if kind=='awos' else s['scan_utc'];r=s['source_received_at_utc'] if kind=='awos' else s['received_at_utc'];i=s['ingested_at_utc']
        if not utc(t)<=utc(r)<=utc(i):raise ValueError('observation chronology')
        # Repeated ingestion of same original record is idempotent; corrections are distinct versions.
        h=digest({k:v for k,v in s.items() if k!='ingested_at_utc'})
        with self.db:self.db.execute('INSERT OR IGNORE INTO obs VALUES(?,?,?,?,?,?)',(kind,t,r,i,h,canonical(s)))

    def hourly_import(self,path,source,received):
        if not source.strip() or len(source)>160:raise ValueError('explicit source required')
        whole=Path(path).read_bytes();sha=hashlib.sha256(whole).hexdigest();rows={}
        with open(path,newline='',encoding='utf-8-sig') as f:
            reader=csv.DictReader(f)
            if not {'end_utc','rain_mm'}<=set(reader.fieldnames or []):raise ValueError('expected end_utc,rain_mm')
            for r in reader:
                t=utc(r['end_utc']);key=stamp(t)
                if t.minute or t.second or t.microsecond or t>received:raise ValueError('invalid hourly end timestamp')
                if not r['rain_mm'].strip() or r['rain_mm'].strip().upper() in ('NA','NAN','NULL','8888','9999'):continue
                try:v=float(r['rain_mm'])
                except ValueError:raise ValueError('rain numeric; use blank for missing')
                if not number(v,0,250):raise ValueError('rain range; convert codes before import')
                if key in rows and rows[key]!=v:raise ValueError('conflicting hourly input')
                rows[key]=v
        with self.db:
            for k,v in rows.items():
                old=self.db.execute('SELECT rain_mm FROM hourly WHERE end_utc=?',(k,)).fetchone()
                if old and old[0]!=v:raise ValueError('conflicting existing hourly label; explicit adjudication required')
                self.db.execute('INSERT OR IGNORE INTO hourly VALUES(?,?,?,?,?)',(k,v,stamp(received),source,sha))
            self.db.execute('INSERT INTO audit(time_utc,kind,detail) VALUES(?,?,?)',(stamp(received),'hourly_import',canonical({'source':source,'file_sha256':sha,'valid_rows':len(rows)})))
        return len(rows)

    def judge(self,scenario_id,stage,decision,note,received,agreement=None):
        """Optional manual shadow judgement for first full 3h window. No alert or model score."""
        if stage not in ('nwp_only','obs_updated') or decision not in ('yes','no','abstain') or not note.strip() or len(note)>1000:raise ValueError('decision contract')
        r=self.db.execute('SELECT payload FROM scenario WHERE id=?',(scenario_id,)).fetchone()
        if not r:raise KeyError('scenario missing')
        s=json.loads(r[0]);a=utc(s['windows'][0]['start_utc'])
        if not utc(s['issued_at_utc'])<=received<a:raise ValueError('judgement must be recorded before target start')
        evidence=[]
        if stage=='nwp_only':
            if agreement is not None:raise ValueError('baseline is model-only')
        else:
            prior=self.db.execute("SELECT received FROM judgement WHERE scenario_id=? AND stage='nwp_only'",(scenario_id,)).fetchone()
            if not prior or utc(prior[0])>=received:raise ValueError('record model-only judgement first')
            if agreement not in ('supported','weakened','unconfirmed'):raise ValueError('observation agreement')
            for kind,maxage in [('awos',5),('satellite',45)]:
                q=self.db.execute('SELECT observed,ingested,hash FROM obs WHERE kind=? AND ingested>? AND ingested<=? AND observed<=? ORDER BY observed DESC LIMIT 1',(kind,prior[0],stamp(received),stamp(received))).fetchone()
                if q and received-utc(q['observed'])<=timedelta(minutes=maxage):evidence.append(dict(kind=kind,observed_at_utc=q['observed'],ingested_at_utc=q['ingested'],sha256=q['hash']))
            if not evidence and agreement!='unconfirmed':raise ValueError('fresh post-baseline observational evidence required')
        data={'scenario_id':scenario_id,'stage':stage,'recorded_at_utc':stamp(received),'target':'first complete 3h window: any observed hourly rain >=10mm','window_start_utc':s['windows'][0]['start_utc'],'window_end_utc':s['windows'][0]['end_utc'],'decision':decision,'agreement':agreement,'note':note,'evidence':evidence,'research_only':True,'baseline_blinding':'forecaster self-attestation; software cannot verify what was seen'}
        with self.db:self.db.execute('INSERT INTO judgement VALUES(?,?,?,?)',(scenario_id,stage,stamp(received),canonical(data)))
        return data

    def paired_summary(self,asof):
        """One earliest issued scenario per first-window start, even if its judgements are absent."""
        selected={}
        for r in self.db.execute('SELECT payload FROM scenario WHERE issued<=? ORDER BY issued,id',(stamp(asof),)):
            s=json.loads(r[0]);selected.setdefault(s['windows'][0]['start_utc'],s)
        counts={'windows_total':len(selected),'completed_hourly':0,'positive_completed_windows':0,'pairs_scored':0,'positive_pairs':0,'paired_independent_heavy_episodes':0,'missing_or_abstained_judgement':0,'incomplete_outcome':0}
        scores={k:dict(hit=0,miss=0,false_alarm=0,correct_negative=0) for k in ('nwp_only','obs_updated')};rows=[]
        # Merge heavy hours by at most two intervening non-heavy, complete
        # hours; a missing intermediate hour breaks episode linkage.
        gauge={utc(r['end_utc']):r['rain_mm'] for r in self.db.execute('SELECT end_utc,rain_mm FROM hourly WHERE received<=? ORDER BY end_utc',(stamp(asof),))};episode={};last=None;eid=0;paired_episodes=set()
        for t,v in gauge.items():
            if v<10:continue
            gap=int((t-last).total_seconds()/3600) if last else 999
            if not last or gap>3 or any(last+timedelta(hours=h) not in gauge for h in range(1,gap)):eid+=1
            episode[t]=eid;last=t
        for s in selected.values():
            a=self.assess(s['scenario_id'],asof)['windows'][0];y=a['observed_any_hour_ge10mm'];j={r['stage']:json.loads(r['payload']) for r in self.db.execute('SELECT stage,payload FROM judgement WHERE scenario_id=? AND received<=?',(s['scenario_id'],stamp(asof)))}
            if y is None:counts['incomplete_outcome']+=1;continue
            counts['completed_hourly']+=1
            counts['positive_completed_windows']+=int(y)
            if not all(k in j and j[k]['decision'] in ('yes','no') for k in scores):counts['missing_or_abstained_judgement']+=1;continue
            counts['pairs_scored']+=1;counts['positive_pairs']+=int(y)
            start=utc(a['start_utc']);paired_episodes.update(episode[start+timedelta(hours=h)] for h in (1,2,3) if start+timedelta(hours=h) in episode)
            for k in scores:
                yes=j[k]['decision']=='yes';c='hit' if y and yes else 'miss' if y else 'false_alarm' if yes else 'correct_negative';scores[k][c]+=1
            rows.append({'scenario_id':s['scenario_id'],'window_start_utc':a['start_utc'],'outcome':y,'nwp_only':j['nwp_only']['decision'],'obs_updated':j['obs_updated']['decision']})
        counts['paired_independent_heavy_episodes']=len(paired_episodes)
        return {'research_only':True,'as_of_utc':stamp(asof),'counts':counts,'scores':scores,'rows':rows,'note':'First complete window only, one earliest-issued scenario per start; episodes allow at most two intervening complete hours; missing intervals split linkage. Block uncertainty and >=30 independent episodes required before confirmatory skill assessment.'}

    def assess(self,scenario_id,asof):
        rec=self.db.execute('SELECT payload FROM scenario WHERE id=?',(scenario_id,)).fetchone()
        if not rec:raise KeyError('scenario missing')
        s=json.loads(rec[0]);issue=utc(s['issued_at_utc'])
        if asof<issue:raise ValueError('assessment before issue')
        rows=[];allrain=[];seen=0
        for w in s['windows']:
            a,b=utc(w['start_utc']),utc(w['end_utc']);ends=[stamp(a+timedelta(hours=h)) for h in (1,2,3)]
            values=[]
            for end in ends:
                r=self.db.execute('SELECT rain_mm FROM hourly WHERE end_utc=? AND received<=?',(end,stamp(asof))).fetchone();values.append(r[0] if r else None)
            n=sum(v is not None for v in values);seen+=n;allrain+=values
            if asof<b:state='pending_window';observed=None;heavy=None;total=None
            elif n<3:state='insufficient_completed_hourly_data';observed=None;heavy=None;total=None
            else:
                total=sum(values);observed='wet' if total>=.1 else 'dry';heavy=any(v>=10 for v in values)
                state='rain_occurrence_supported' if observed==w['expected_rain_occurrence'] else 'rain_occurrence_contradicted'
            # Model/observation residuals only at the valid-time endpoint and only observations ingested by as-of.
            compare=None
            if asof>=b:
                candidates=self.db.execute("SELECT payload FROM obs WHERE kind='awos' AND observed BETWEEN ? AND ? AND ingested<=? ORDER BY observed",(stamp(b-timedelta(minutes=10)),stamp(b+timedelta(minutes=10)),stamp(asof))).fetchall()
                if candidates:
                    q=min((json.loads(r[0]) for r in candidates),key=lambda x:abs((utc(x['observed_at_utc'])-b).total_seconds()));v=q['values'];res={}
                    for k in MODEL_FIELDS:
                        if number(v.get(k)) and number(w.get(k)):
                            delta=v[k]-w[k];res[k]=((delta+180)%360-180) if k=='wind_direction_deg' else delta
                    compare={'observed_at_utc':q['observed_at_utc'],'observed_minus_model':res,'not_a_confirmation_threshold':True}
            rows.append({'start_utc':w['start_utc'],'end_utc':w['end_utc'],'expected_rain_occurrence':w['expected_rain_occurrence'],'status':state,'completed_hours':n,'observed_rain_mm':total,'observed_any_hour_ge10mm':heavy,'observed_occurrence':observed,'surface_residuals':compare})
        recent={}
        for k,maxage in [('awos',5),('satellite',45)]:
            q=self.db.execute('SELECT payload,observed FROM obs WHERE kind=? AND ingested<=? AND observed<=? ORDER BY observed DESC,ingested DESC LIMIT 1',(k,stamp(asof),stamp(asof))).fetchone()
            recent[k]={'status':'fresh_context','data':json.loads(q['payload'])} if q and asof-utc(q['observed'])<=timedelta(minutes=maxage) else {'status':'unavailable_or_stale','data':None}
        full=seen==12 and asof>=utc(s['windows'][-1]['end_utc'])
        return {'schema':'wawp-scenario-assessment-v1','research_only':True,'scenario_id':scenario_id,'as_of_utc':stamp(asof),'status':'complete' if full else ('pending' if asof<utc(s['windows'][-1]['end_utc']) else 'insufficient_hourly_data'),'complete_hourly_count':seen,'observed_any_hour_ge10mm':any(v>=10 for v in allrain) if full else None,'windows':rows,'live_context':recent,'warning_or_probability_generated':False}


def write_json(path,obj):Path(path).write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def main():
    p=argparse.ArgumentParser();p.add_argument('--db',default='scenario_shadow.db');sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('issue');a.add_argument('json');a=sub.add_parser('awos');a.add_argument('json');a=sub.add_parser('satellite');a.add_argument('json')
    a=sub.add_parser('hourly');a.add_argument('csv');a.add_argument('--source',required=True)
    a=sub.add_parser('judge');a.add_argument('scenario_id');a.add_argument('--stage',choices=['nwp_only','obs_updated'],required=True);a.add_argument('--decision',choices=['yes','no','abstain'],required=True);a.add_argument('--note',required=True);a.add_argument('--agreement',choices=['supported','weakened','unconfirmed'])
    a=sub.add_parser('summary');a.add_argument('--output',required=True)
    a=sub.add_parser('assess');a.add_argument('scenario_id');a.add_argument('--output',required=True)
    args=p.parse_args();ledger=Ledger(args.db);t=now()
    if args.action=='issue':ledger.issue(json.loads(Path(args.json).read_text()))
    elif args.action=='awos':ledger.observe('awos',awos_snapshot(json.loads(Path(args.json).read_text()),t))
    elif args.action=='satellite':ledger.observe('satellite',satellite_snapshot(json.loads(Path(args.json).read_text()),t))
    elif args.action=='hourly':print('valid hourly rows:',ledger.hourly_import(args.csv,args.source,t))
    elif args.action=='judge':print(json.dumps(ledger.judge(args.scenario_id,args.stage,args.decision,args.note,t,args.agreement),indent=2))
    elif args.action=='summary':write_json(args.output,ledger.paired_summary(t))
    else:write_json(args.output,ledger.assess(args.scenario_id,t))


if __name__=='__main__':main()
