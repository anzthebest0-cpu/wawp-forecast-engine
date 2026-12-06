"""Research-only common-case verification of archived provider cycles at WAWP."""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from src.archive_single_runs import verify_bundle
from src.meteorological_contract import RAIN_EVENT_SHADOW_MM_H
from src.shadow_research import CORE, PARAMS, parse_time, scalar
from src.model_registry import PREVIEW_MODEL_REGISTRY
from src.retrospective_observations import read_extended_obs

UTC = timezone.utc
LOCAL = timezone(timedelta(hours=8))
LEADS = {"12–24 h": (12, 24), "25–48 h": (25, 48), "49–72 h": (49, 72), "73–96 h": (73, 96)}
COHORTS = {"core": tuple(CORE), "all": tuple(PREVIEW_MODEL_REGISTRY)}
MIN_DAYS = 10
MIN_PAIRS = 20
MIN_BLOCKS = 8
MIN_WET_DAYS = 10


def load_runs(folder, first_obs, last_obs):
    """Validate entire bundles, exclude conflicting versions and non-common cycles."""
    runs, planned, conflicts = {}, set(), set()
    verified = 0
    for path in sorted(Path(folder).glob("single-runs-*.zip")):
        if not re.fullmatch(r"single-runs-\d{8}-\d{8}-.+\.zip", path.name):
            continue
        manifest = verify_bundle(path)
        verified += 1
        with zipfile.ZipFile(path) as archive:
            for record in manifest["records"]:
                init = parse_time(record["initialization_utc"])
                if init.hour not in (0, 12) or init + timedelta(hours=96) < first_obs or init + timedelta(hours=12) > last_obs:
                    continue
                key = (record["model"], init)
                planned.add(key)
                if record["status"] != "accepted" or key in conflicts:
                    continue
                if key in runs:
                    if record["sha256"] != runs[key][0]:
                        conflicts.add(key)
                        del runs[key]
                    continue
                runs[key] = (record["sha256"], json.loads(archive.read(record["member"])))
    return runs, planned, conflicts, verified


def observation_at(obs, valid, parameter):
    row = obs.get(valid, {})
    if parameter == "wind_direction_10m" and not (scalar(row.get("wind_speed_10m"), "wind_speed_10m") or 0) > 0:
        return None
    return scalar(row.get(parameter), parameter)


def forecast_value(payload, lead, parameter):
    if payload is None or payload["hourly_units"].get(parameter) != PARAMS[parameter][0]:
        return None
    values = payload["hourly"].get(parameter, [])
    if lead >= len(values):
        return None
    if parameter == "wind_direction_10m" and not (forecast_value(payload, lead, "wind_speed_10m") or 0) > 0:
        return None
    return scalar(values[lead], parameter)


def interval(errors, dates):
    """Resample whole WITA calendar weeks, retaining within-week dependence."""
    blocks = np.array([d.toordinal() // 7 for d in dates])
    unique, inverse = np.unique(blocks, return_inverse=True)
    if len(unique) < MIN_BLOCKS:
        return None
    counts = np.bincount(inverse)
    totals = np.bincount(inverse, weights=errors)
    rng = np.random.default_rng(20261206)
    select = rng.integers(0, len(unique), (500, len(unique)))
    means = totals[select].sum(axis=1) / counts[select].sum(axis=1)
    return [round(float(x), 3) for x in np.quantile(means, [0.025, 0.975])]


def rounded(value):
    return round(float(value), 3) if math.isfinite(value) else None


def ratio(a, b):
    return rounded(a / b) if b else None


def summarize(cases, members, parameter, event_threshold=RAIN_EVENT_SHADOW_MM_H):
    # Each row represents one initialization/lead pair on a common sample.
    dates = [t.astimezone(LOCAL).date() for t, _, _ in cases]
    n, days = len(cases), len(set(dates))
    result = {"n": n, "days": days, "valid_hours": len({t for t, _, _ in cases}), "scores": {}}
    if n < MIN_PAIRS or days < MIN_DAYS:
        return result
    obs = np.array([y for _, y, _ in cases])
    forecasts = np.array([x for _, _, x in cases])
    circular = parameter == "wind_direction_10m"
    reference_errors = forecasts[:, members.index("GFS_GLOBAL")] - obs if "GFS_GLOBAL" in members else None
    if circular and reference_errors is not None:
        reference_errors = (reference_errors + 180) % 360 - 180
    for i, model in enumerate(members):
        fc = forecasts[:, i]
        err = fc - obs
        if circular:
            err = (err + 180) % 360 - 180
            resultant = np.exp(1j * np.deg2rad(err)).mean()
            bias = rounded(np.rad2deg(np.angle(resultant))) if abs(resultant) > 1e-6 else None
        else:
            bias = rounded(err.mean())
        score = {"bias": bias, "mae": rounded(np.abs(err).mean()), "rmse": rounded(np.sqrt(np.square(err).mean())),
                 "bias_ci95": None if circular else interval(err, dates)}
        if reference_errors is not None:
            delta = np.abs(err) - np.abs(reference_errors)
            score["mae_delta_vs_gfs"] = rounded(delta.mean())
            score["mae_delta_ci95"] = interval(delta, dates)
        if parameter == "precipitation":
            observed = obs >= event_threshold
            predicted = fc >= event_threshold
            hits = int((observed & predicted).sum())
            misses = int((observed & ~predicted).sum())
            false = int((~observed & predicted).sum())
            wet_days = len({date for date, wet in zip(dates, observed) if wet})
            score.update({"wet_pairs": hits + misses, "wet_days": wet_days,
                          "csi": ratio(hits, hits + misses + false) if wet_days >= MIN_WET_DAYS else None,
                          "pod": ratio(hits, hits + misses) if wet_days >= MIN_WET_DAYS else None,
                          "far": ratio(false, hits + false) if wet_days >= MIN_WET_DAYS else None})
        result["scores"][model] = score
    return result


def season(t):
    return "wet" if t.astimezone(LOCAL).month in (11, 12, 1, 2, 3, 4) else "dry"


def build_report(runs, planned, conflicts, verified, obs, as_of):
    if not obs:
        raise ValueError("No hourly observation archive")
    obs = {t: row for t, row in obs.items() if t <= as_of}
    if not obs:
        raise ValueError("No elapsed observation hours")
    init_times = sorted({init for _, init in planned})
    bins = collections.defaultdict(list)
    support = collections.Counter()
    observed_candidates = collections.Counter()
    first_pair, last_pair = None, None
    for init in init_times:
        payloads = {model: runs.get((model, init), (None, None))[1] for model in PREVIEW_MODEL_REGISTRY}
        for band, (low, high) in LEADS.items():
            for lead in range(low, high + 1):
                valid = init + timedelta(hours=lead)
                if valid not in obs:
                    continue
                hour = valid.astimezone(LOCAL).hour
                for parameter in PARAMS:
                    y = observation_at(obs, valid, parameter)
                    if y is None:
                        continue
                    observed_candidates[parameter] += 1
                    values = {m: forecast_value(payload, lead, parameter) for m, payload in payloads.items()}
                    for model, val in values.items():
                        if val is not None:
                            support[(model, parameter)] += 1
                    for name, members in COHORTS.items():
                        x = [values[m] for m in members]
                        if None in x:
                            continue
                        first_pair = valid if first_pair is None else min(first_pair, valid)
                        last_pair = valid if last_pair is None else max(last_pair, valid)
                        for subset in ("all", season(valid)):
                            bins[(name, subset, band, parameter, None)].append((valid, y, x))
                            bins[(name, subset, band, parameter, hour)].append((valid, y, x))
    groups = {}
    for cohort, members in COHORTS.items():
        groups[cohort] = {}
        for subset in ("all", "wet", "dry"):
            groups[cohort][subset] = {}
            for band in LEADS:
                groups[cohort][subset][band] = {}
                for parameter in PARAMS:
                    groups[cohort][subset][band][parameter] = {
                        "overall": summarize(bins[(cohort, subset, band, parameter, None)], members, parameter),
                        "hours": [summarize(bins[(cohort, subset, band, parameter, h)], members, parameter) for h in range(24)],
                    }
    return {
        "schema": "wawp-retrospective-verification-v1",
        "generated_at_utc": as_of.isoformat(),
        "observation_start_utc": min(obs).isoformat(), "observation_end_utc": max(obs).isoformat(),
        "paired_start_utc": first_pair.isoformat() if first_pair else None,
        "paired_end_utc": last_pair.isoformat() if last_pair else None,
        "observation_hours": len(obs), "verified_bundles": verified,
        "planned_cycles": len(planned), "accepted_cycles": len(runs), "conflicting_cycles": len(conflicts),
        "cohorts": COHORTS, "units": {p: v[0] for p, v in PARAMS.items()},
        "min_pairs": MIN_PAIRS, "min_days": MIN_DAYS, "min_ci_weeks": MIN_BLOCKS,
        "min_wet_days": MIN_WET_DAYS,
        "rain_threshold_mm_h": RAIN_EVENT_SHADOW_MM_H,
        "coverage": {p: {"observed_candidates": observed_candidates[p],
                         "by_model": {m: support[(m, p)] for m in PREVIEW_MODEL_REGISTRY}} for p in PARAMS},
        "groups": groups,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--obs", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, help="Optional exact retained compressed September checkpoint")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    obs, provenance = read_extended_obs(args.obs, args.checkpoint)
    runs, planned, conflicts, verified = load_runs(args.historical, min(obs), max(obs))
    # Use only elapsed outcomes; never assign forecast values to missing hours.
    report = build_report(runs, planned, conflicts, verified, obs, datetime.now(UTC))
    report["observation_provenance"] = provenance
    args.out.parent.mkdir(parents=True, exist_ok=True)
    groups = report.pop("groups")
    for parameter in PARAMS:
        subset = {c: {s: {b: groups[c][s][b][parameter] for b in LEADS} for s in ("all", "wet", "dry")} for c in COHORTS}
        payload = {"schema": report["schema"], "generated_at_utc": report["generated_at_utc"], "parameter": parameter, "groups": subset}
        body = (json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
        (args.out.parent / f"retrospective-{parameter}.json.gz").write_bytes(gzip.compress(body, mtime=0))
    args.out.write_text(json.dumps(report, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("groups", "coverage")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
