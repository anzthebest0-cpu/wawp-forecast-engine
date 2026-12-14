"""Research-only E1 raw error decomposition. Emits aggregates, never station rows."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

THRESHOLDS = (.1, .5, 1., 1.5, 5., 10., 20.)
START, END = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-07-01")


def ratio(a, b):
    return float(a / b) if b else None


def metrics(x, y, q):
    pred, obs = x >= q, y >= q
    groups = {"hits": pred & obs, "misses": ~pred & obs,
              "false_alarms": pred & ~obs, "correct_negatives": ~pred & ~obs}
    cells = {k: {"count": int(mask.sum()),
                 "signed_error_per_all_hour": float((x[mask]-y[mask]).sum()/len(y)),
                 "absolute_error_per_all_hour": float(abs(x[mask]-y[mask]).sum()/len(y))}
             for k, mask in groups.items()}
    h, m, f = (cells[k]["count"] for k in ("hits", "misses", "false_alarms"))
    return {"n": len(y), "cells": cells, "POD": ratio(h,h+m), "FAR": ratio(f,h+f),
            "CSI": ratio(h,h+m+f), "frequency_bias": ratio(h+f,h+m),
            "MAE": float(abs(x-y).mean()), "bias": float((x-y).mean())}


def analyze(pairs, models):
    p = pairs.loc[(pairs.valid_time_utc >= START) & (pairs.valid_time_utc < END)
                  & pairs.model.isin(models)].copy()
    if p.empty:
        raise ValueError("No eligible evaluation records")
    if p.duplicated(["model", "valid_time_utc"]).any():
        raise ValueError("Duplicate model/valid time")
    if p.groupby("valid_time_utc").observed_rain.nunique(dropna=False).gt(1).any():
        raise ValueError("Conflicting observation labels")
    x = p.pivot(index="valid_time_utc", columns="model", values="forecast_rain").reindex(columns=models)
    y = p.groupby("valid_time_utc").observed_rain.first().reindex(x.index)
    if not (np.isfinite(y).all() and (y >= 0).all()):
        raise ValueError("Invalid observed amount")
    arr = x.to_numpy(dtype=float)
    valid = np.isfinite(arr) & (arr >= 0)
    complete, available = valid.all(axis=1), valid.sum(axis=1) >= 2
    if not complete.any():
        raise ValueError("No complete member cases")
    z, o = arr[complete], y.to_numpy()[complete]
    preds = {**{m:z[:,i] for i,m in enumerate(models)}, "median":np.median(z,axis=1),
             "mean":z.mean(axis=1), "upper_quartile":np.quantile(z,.75,axis=1),
             "any_member_max":z.max(axis=1)}
    out = {}
    for q in THRESHOLDS:
        k, wet = (z >= q).sum(axis=1), o >= q
        med = preds["median"] >= q
        out[str(q)] = {"observed_wet":int(wet.sum()),
            "wet_member_count_histogram":np.bincount(k[wet],minlength=len(models)+1).tolist(),
            "dry_member_count_histogram":np.bincount(k[~wet],minlength=len(models)+1).tolist(),
            "median_missed_with_member_hit":int((wet & ~med & (k>0)).sum()),
            "all_members_missed":int((wet & (k==0)).sum()),
            "scores":{m:metrics(a,o,q) for m,a in preds.items()}}
    old = np.nanmedian(np.where(valid,arr,np.nan)[available],axis=1)
    old_y = y.to_numpy()[available]
    return {"status":"exploratory_raw_only", "historical_receipt_verified":False,
            "models":list(models), "available_member_hours":int(available.sum()),
            "all_member_hours":int(complete.sum()), "member_available_hours":dict(zip(models,map(int,valid.sum(axis=0)))),
            "thresholds":out,"available_member_median":{str(q):metrics(old,old_y,q) for q in THRESHOLDS},
            "comparison_to_august_audit":{"expected_available_hours":4224,"expected_complete_hours":4219,
              "available_count_matches":int(available.sum())==4224,"complete_count_matches":int(complete.sum())==4219,
              "expected_wet_counts":{"0.1":348,"1.0":95,"1.5":79,"5.0":30,"10.0":15,"20.0":3}},
            "limitations":["Provider-returned hourly fields; native hourly cadence and receipt chronology not established",
                           "No QM fits, timing replay, spatial attribution or probabilistic comparison",
                           "Any-member max is a diagnostic, not operational amount guidance",
                           "Matching aggregate counts do not establish identical source rows"]}


def self_test():
    models=list("abcdefgh")
    times=pd.date_range("2026-01-01", periods=4, freq="h")
    values=[[6,0,0,0,0,0,0,0],[4,3,2,1,0,0,0,0],[7,0,0,0,0,0,0,0],[0]*8]
    p=pd.DataFrame([(m,t,values[i][j],[6,8,0,0][i]) for i,t in enumerate(times)
                    for j,m in enumerate(models) if not(i==3 and j==7)],
                   columns=["model","valid_time_utc","forecast_rain","observed_rain"])
    r=analyze(p,models); q=r["thresholds"]["5.0"]
    assert r["available_member_hours"]==4 and r["all_member_hours"]==3
    assert q["observed_wet"]==2 and q["median_missed_with_member_hit"]==1 and q["all_members_missed"]==1
    assert q["scores"]["any_member_max"]["FAR"]==.5 and q["scores"]["median"]["FAR"] is None
    assert abs(sum(c["absolute_error_per_all_hour"] for c in q["scores"]["mean"]["cells"].values())-q["scores"]["mean"]["MAE"])<1e-10
    try:
        analyze(pd.concat([p,p.iloc[:1]]),models)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate not rejected")
    print("PASS: six synthetic invariants")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--database",type=Path); ap.add_argument("--expected-sha256")
    ap.add_argument("--out",type=Path); ap.add_argument("--self-test",action="store_true")
    a=ap.parse_args()
    if a.self_test:
        self_test(); return
    if not a.database or not a.expected_sha256 or not a.out:
        ap.error("verified database, digest and new output required")
    if a.out.exists() or Path(str(a.database)+"-wal").exists():
        raise ValueError("Require new output and closed snapshot")
    with a.database.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest != a.expected_sha256.lower():
        raise ValueError("Snapshot checksum mismatch")
    from src.rainfall_shadow_replay import load_historical_rain_pairs, ACTIVE_MODELS
    with closing(sqlite3.connect(a.database.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
            raise ValueError("SQLite integrity failure")
        p,qc=load_historical_rain_pairs(conn)
    result=analyze(p,ACTIVE_MODELS)
    result.update(snapshot_sha256=digest,loader_qc=qc)
    fd=os.open(a.out,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"w") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print("Aggregate E1 output completed; cohort match checks recorded")

if __name__=="__main__":
    main()
