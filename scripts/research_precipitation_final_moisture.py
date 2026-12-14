"""Final bounded historical comparison; no operational writes."""
import argparse,hashlib,json,sqlite3
from pathlib import Path
from contextlib import closing
import numpy as np
import pandas as pd
from src.rainfall_shadow_replay import load_historical_rain_pairs,ACTIVE_MODELS
from scripts.research_precipitation_exploratory import common,blocks
from scripts.research_precipitation_predictor_ablation import matrix,label,score,compare
from scripts.research_precipitation_physical_hurdle import load_physical,adaptive_predict,START,CUT,STOP,ORIGINS
from scripts.research_precipitation_model_physics_intensity import local_features

def run(p,raw):
    hourly=common(raw);hourly=hourly.loc[(hourly.index>=START)&(hourly.index<STOP)]
    assert (int((hourly.index<CUT).sum()),int((hourly.index>=CUT).sum()))==(25660,4219)
    b=blocks(hourly,6)
    f=local_features(p,"moisture",["temperature","dewpoint","humidity"],"UKMO_GLOBAL_10KM",hourly.index)
    idx=b.index.intersection(f.index);d=b.loc[idx]
    x=matrix(d,1.)[:,:2];z=np.column_stack([x,f.loc[idx].to_numpy()])
    rows=[]
    for t in ORIGINS:
        # Preserve the original disjoint 90d intercept protocol on common cases.
        m=(idx>=t)&(idx<t+pd.offsets.MonthBegin(1))
        if not m.any():continue
        a,ok=adaptive_predict(d,x,1.,t,m);c,ok2=adaptive_predict(d,z,1.,t,m)
        if a is None or c is None:continue
        assert ok==ok2
        rows.append(pd.DataFrame({"y":label(d.loc[m],1.),"base":a,"aug":c,"offset_fit":ok},index=idx[m]))
    s=pd.concat(rows).sort_index();assert not s.index.has_duplicates
    def summarize(v):
        y=v.y.to_numpy();a=v.base.to_numpy();c=v.aug.to_numpy()
        return {"n":len(v),"wet":int(y.sum()),"offset_fit_fraction":float(v.offset_fit.mean()),
                "baseline":score(a,y),"augmented":score(c,y),"paired":compare(c,a,y,v.index)}
    out={"development":summarize(s.loc[s.index<CUT]),"reused_evaluation":summarize(s.loc[s.index>=CUT]),
        "available_dev_blocks":int((idx<CUT).sum()),"available_test_blocks":int((idx>=CUT).sum()),
        "parent_dev_blocks":int((b.index<CUT).sum()),"parent_test_blocks":int((b.index>=CUT).sum()),
        "scope":"one predeclared exploratory contrast, eight stitched rain members plus UKMO DPD/RH, matched training and scoring support",
        "limitations":["No source receipt or lead provenance","2026 reused, not confirmatory","No causal or family-equal exact-cycle claim","No changes to production"]}
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--database",type=Path);p.add_argument("--expected-sha256");p.add_argument("--out",type=Path);a=p.parse_args()
    if a.self_test:
        ix=pd.date_range("2025-01-01 01:00",periods=12,freq="h")
        d=pd.DataFrame({"model":"UKMO_GLOBAL_10KM","valid_time_utc":ix,"temperature":30.,"dewpoint":25.,"humidity":75.})
        f=local_features(d,"moisture",["temperature","dewpoint","humidity"],"UKMO_GLOBAL_10KM",ix)
        assert len(f)==2 and np.allclose(f.dpd,5.) and len(local_features(d.iloc[1:],"moisture",["temperature","dewpoint","humidity"],"UKMO_GLOBAL_10KM",ix))==1
        print("PASS: complete moisture blocks, gaps and depression");return
    if not a.database or not a.expected_sha256 or not a.out:p.error("verified snapshot required")
    if a.out.exists() or Path(str(a.database)+"-wal").exists():raise ValueError("Require closed source and new output")
    with a.database.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=a.expected_sha256:raise ValueError("Snapshot digest mismatch")
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Integrity failure")
        raw,qc=load_historical_rain_pairs(conn);phys,inv=load_physical(conn,raw)
    out=run(phys,raw);out["sha256"]=digest
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("Moisture contrast",json.dumps(out,allow_nan=False))
if __name__=="__main__":main()
