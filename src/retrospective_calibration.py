"""Rolling-origin, paired retrospective calibration research for WAWP.

Independent of the production forecast path. This is a historical replay:
provider initialization is verified, historical dissemination is unknown.
"""
from __future__ import annotations

import argparse
import collections
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from src.retrospective_observations import read_extended_obs
from src.retrospective_verification import (
    LEADS, LOCAL, forecast_value, interval, load_runs, observation_at, rounded, summarize,
)
from src.shadow_research import CORE, PARAMS
from src.meteorological_contract import RAIN_EVENT_SHADOW_MM_H, RAIN_3H_SHADOW_MM

UTC = timezone.utc
VARIABLES = ("temperature_2m", "dew_point_2m", "pressure_msl", "wind_speed_10m")
MEMBERS = (*CORE, "FAMILY_EQUAL")
WEIGHTS = np.array([0.5 if m in ("ECMWF_HRES", "ECMWF_IFS_9KM") else 1.0 for m in CORE]) / 6
METHODS = ("raw", "mean30", "daynight30", "hour30", "hour30_shrunk", "hour60_shrunk", "season_hour", "qm30")
MIN_TRAIN_DAYS = 15
MIN_TRAIN_PAIRS = 100
MIN_HOUR_DAYS = 10
EVALUATION_START = datetime(2026, 5, 15, tzinfo=UTC)


def local_day(t):
    return t.astimezone(LOCAL).date()


def wet_season(t):
    return t.astimezone(LOCAL).month in (11, 12, 1, 2, 3, 4)


def pair_matrix(runs, planned, obs, parameter, low, high):
    rows = []
    for init in sorted({t for _, t in planned}):
        payloads = [runs.get((m, init), (None, None))[1] for m in CORE]
        if any(p is None for p in payloads):
            continue
        for lead in range(low, high + 1):
            valid = init + timedelta(hours=lead)
            y = observation_at(obs, valid, parameter)
            if y is None:
                continue
            x = [forecast_value(p, lead, parameter) for p in payloads]
            if None in x:
                continue
            rows.append((init, valid, y, [*x, float(np.dot(x, WEIGHTS))]))
    return rows


def eligible(mask, days, minimum_days, minimum_pairs):
    return int(mask.sum()) >= minimum_pairs and len(np.unique(days[mask])) >= minimum_days


def conditioned_error(errors, hours, days, mask, targets, shrink=False):
    """Past-only bias with an all-hour fallback and optional day-count shrinkage."""
    global_bias = errors[mask].mean(axis=0)
    output = np.broadcast_to(global_bias, (len(targets), errors.shape[1])).copy()
    fallback = np.ones(len(targets), dtype=bool)
    for h in np.unique(targets):
        cell = mask & (hours == h)
        n_days = len(np.unique(days[cell]))
        if n_days < MIN_HOUR_DAYS:
            continue
        weight = n_days / (n_days + 15) if shrink else 1.0
        output[targets == h] = weight * errors[cell].mean(axis=0) + (1 - weight) * global_bias
        fallback[targets == h] = False
    return output, fallback


def quantile_map(training_x, training_y, target_x):
    quantiles = np.linspace(0, 1, 21)
    xq = np.quantile(training_x, quantiles, axis=0)
    yq = np.quantile(training_y, quantiles)
    result = np.empty_like(target_x)
    for col in range(target_x.shape[1]):
        knots, inverse = np.unique(xq[:, col], return_inverse=True)
        delta = yq - xq[:, col]
        delta = np.bincount(inverse, weights=delta) / np.bincount(inverse)
        result[:, col] = target_x[:, col] + np.interp(target_x[:, col], knots, delta)
    return result


def replay(rows, parameter):
    if not rows:
        return [], {}
    init = np.array([int(r[0].timestamp()) for r in rows])
    valid = np.array([int(r[1].timestamp()) for r in rows])
    hours = np.array([r[1].astimezone(LOCAL).hour for r in rows])
    days = np.array([local_day(r[1]).toordinal() for r in rows])
    wet = np.array([wet_season(r[1]) for r in rows])
    y = np.array([r[2] for r in rows])
    x = np.array([r[3] for r in rows])
    errors = x - y[:, None]
    out = []
    fallback_counts = collections.Counter()
    lower, upper = PARAMS[parameter][1:]
    for cycle in np.unique(init):
        if cycle < EVALUATION_START.timestamp():
            continue
        # Use outcomes ending at least one hour before initialization.
        cutoff = cycle - 3600
        past = (valid <= cutoff) & (init < cycle)
        masks = {d: past & (valid > cutoff - d * 86400) for d in (30, 60)}
        if not eligible(masks[30], days, MIN_TRAIN_DAYS, MIN_TRAIN_PAIRS):
            continue
        # All candidates must score identical future cases.
        test = (init == cycle)
        target, target_hour = x[test], hours[test]
        mask = masks[30]
        mean = errors[mask].mean(axis=0)
        daynight = ((hours >= 7) & (hours <= 18)).astype(int)
        hour, no_hour = conditioned_error(errors, hours, days, mask, target_hour)
        shrunk, no_shrunk = conditioned_error(errors, hours, days, mask, target_hour, True)
        m60 = masks[60] if eligible(masks[60], days, MIN_TRAIN_DAYS, MIN_TRAIN_PAIRS) else mask
        hour60, no60 = conditioned_error(errors, hours, days, m60, target_hour, True)
        # Day/night grouping uses the same support rule.
        dn, no_dn = conditioned_error(errors, daynight, days, mask, daynight[test])
        seasonal = shrunk.copy()
        season_fallback = np.ones(len(target), dtype=bool)
        for state in (False, True):
            target_season = wet[test] == state
            smask = past & (wet == state) & (valid > cutoff - 365 * 86400)
            if not target_season.any() or not eligible(smask, days, MIN_TRAIN_DAYS, MIN_TRAIN_PAIRS):
                continue
            values, fallback = conditioned_error(errors, hours, days, smask, target_hour[target_season], True)
            seasonal[target_season] = values
            season_fallback[target_season] = fallback
        predictions = {
            "raw": target,
            "mean30": target - mean,
            "daynight30": target - dn,
            "hour30": target - hour,
            "hour30_shrunk": target - shrunk,
            "hour60_shrunk": target - hour60,
            "season_hour": target - seasonal,
            "qm30": quantile_map(x[mask], y[mask], target),
        }
        for name, flag in (("daynight30", no_dn), ("hour30", no_hour), ("hour30_shrunk", no_shrunk),
                           ("hour60_shrunk", no60), ("season_hour", season_fallback)):
            fallback_counts[name] += int(flag.sum())
        for name in METHODS[1:]:
            predictions[name] = predictions[name].clip(lower, upper)
        # Scoring arrays are private until aggregated by group.
        for i, row_index in enumerate(np.flatnonzero(test)):
            out.append((rows[row_index][1], y[row_index], [predictions[m][i] for m in METHODS], rows[row_index][0]))
    return out, dict(fallback_counts)


def score(cases):
    if not cases:
        return {"n": 0, "days": 0, "models": {}}
    dates = [local_day(r[0]) for r in cases]
    actual = np.array([r[1] for r in cases])
    pred = np.array([r[2] for r in cases])
    errors = pred - actual[:, None, None]
    models = {}
    for i, model in enumerate(MEMBERS):
        raw_loss = np.abs(errors[:, 0, i])
        models[model] = {}
        for j, method in enumerate(METHODS):
            e = errors[:, j, i]
            delta = np.abs(e) - raw_loss
            models[model][method] = {
                "mae": rounded(np.abs(e).mean()),
                "rmse": rounded(np.sqrt(np.mean(e ** 2))),
                "bias": rounded(e.mean()),
                "mae_delta_vs_raw": rounded(delta.mean()),
                "ci95_week_block": None if j == 0 else interval(delta, dates),
            }
    return {"n": len(cases), "days": len(set(dates)), "valid_hours": len({r[0] for r in cases}),
            "valid_start_utc": min(r[0] for r in cases).isoformat(),
            "valid_end_utc": max(r[0] for r in cases).isoformat(), "models": models}


def period(t):
    month = t.astimezone(LOCAL).month
    return "May–Jun" if month <= 6 else "Jul–Sep" if month <= 9 else "Oct–Nov"


def rain_blocks(rows, hours):
    """Complete UTC-aligned accumulated windows within one initialization and band."""
    lookup = {(init, valid): (y, x) for init, valid, y, x in rows}
    cases = []
    for init, valid, _, _ in rows:
        if valid.hour % hours:
            continue
        window = [lookup.get((init, valid - timedelta(hours=i))) for i in range(hours)]
        if any(w is None for w in window):
            continue
        cases.append((valid, sum(w[0] for w in window), np.sum([w[1] for w in window], axis=0)))
    return cases


def run_research(runs, planned, obs):
    results, joint = {}, {}
    rainfall = {}
    for parameter in VARIABLES:
        by_band, all_scored, fallback = {}, [], collections.Counter()
        for band, (low, high) in LEADS.items():
            rows = pair_matrix(runs, planned, obs, parameter, low, high)
            cases, support = replay(rows, parameter)
            all_scored.extend(cases)
            fallback.update(support)
            by_band[band] = score(cases)
        results[parameter] = {
            "all": score(all_scored),
            "lead_bands": by_band,
            "periods": {p: score([r for r in all_scored if period(r[0]) == p]) for p in ("May–Jun", "Jul–Sep", "Oct–Nov")},
            "night": score([r for r in all_scored if r[0].astimezone(LOCAL).hour not in range(7, 19)]),
            "day": score([r for r in all_scored if r[0].astimezone(LOCAL).hour in range(7, 19)]),
            "observed_hourly_rain_event": score([r for r in all_scored
                if (observation_at(obs, r[0], "precipitation") or 0) >= RAIN_EVENT_SHADOW_MM_H]),
            "observed_non_event": score([r for r in all_scored
                if observation_at(obs, r[0], "precipitation") is not None
                and observation_at(obs, r[0], "precipitation") < RAIN_EVENT_SHADOW_MM_H]),
            "fallback_pairs": dict(fallback),
        }
        if parameter in VARIABLES[:2]:
            joint[parameter] = {(r[3], r[0]): np.array(r[2]) for r in all_scored}
        print("completed", parameter, results[parameter]["all"]["n"], flush=True)
    for band, (low, high) in LEADS.items():
        rows = pair_matrix(runs, planned, obs, "precipitation", low, high)
        cases = [(valid, y, x) for _, valid, y, x in rows]
        rainfall[band] = summarize(cases, MEMBERS, "precipitation")
        rainfall[band]["unique_wet_valid_hours"] = len({valid for valid, y, _ in cases if y >= RAIN_EVENT_SHADOW_MM_H})
        rainfall[band]["complete_blocks"] = {}
        for hours, threshold in ((3, RAIN_3H_SHADOW_MM), (6, 1.0)):
            blocks = rain_blocks(rows, hours)
            result = summarize(blocks, MEMBERS, "precipitation", event_threshold=threshold)
            result["threshold_mm_per_block"] = threshold
            result["unique_wet_valid_ends"] = len({valid for valid, y, _ in blocks if y >= threshold})
            rainfall[band]["complete_blocks"][str(hours)] = result
    common = sorted(set(joint[VARIABLES[0]]) & set(joint[VARIABLES[1]]))
    exceed = np.array([joint[VARIABLES[1]][key] > joint[VARIABLES[0]][key] + 1e-6 for key in common])
    consistency = {"paired_temperature_dewpoint_cases": len(common), "td_exceeds_temperature": {
        member: {method: int(exceed[:, j, i].sum()) for j, method in enumerate(METHODS)}
        for i, member in enumerate(MEMBERS)}} if common else {"paired_temperature_dewpoint_cases": 0}
    if common:
        i, j = MEMBERS.index("FAMILY_EQUAL"), METHODS.index("hour30")
        constrained = []
        for key in common:
            y = observation_at(obs, key[1], "dew_point_2m")
            temp = joint[VARIABLES[0]][key][j, i]
            td = joint[VARIABLES[1]][key][j, i]
            raw = joint[VARIABLES[1]][key][0, i]
            constrained.append((key[1], y, raw, td, min(temp, td)))
        def cap_scores(rows):
            if not rows:
                return {"n": 0, "days": 0}
            errors = np.array([[r[2] - r[1], r[3] - r[1], r[4] - r[1]] for r in rows])
            return {"n": len(rows), "days": len({local_day(r[0]) for r in rows}),
                    "raw_mae": rounded(np.abs(errors[:, 0]).mean()),
                    "independent_hour30_mae": rounded(np.abs(errors[:, 1]).mean()),
                    "capped_hour30_mae": rounded(np.abs(errors[:, 2]).mean()),
                    "capped_delta_vs_raw_ci95_week_block": interval(np.abs(errors[:, 2]) - np.abs(errors[:, 0]), [local_day(r[0]) for r in rows])}
        consistency["family_equal_dewpoint_cap"] = {
            "all": cap_scores(constrained),
            "observed_rain_event": cap_scores([r for r in constrained
                if (observation_at(obs, r[0], "precipitation") or 0) >= RAIN_EVENT_SHADOW_MM_H]),
        }
    return results, rainfall, consistency


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--historical", type=Path, required=True)
    p.add_argument("--obs", type=Path, required=True)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    obs, provenance = read_extended_obs(a.obs, a.checkpoint)
    runs, planned, conflicts, bundles = load_runs(a.historical, min(obs), max(obs))
    scores, rain, consistency = run_research(runs, planned, obs)
    report = {
        "schema": "wawp-rolling-origin-calibration-v1", "research_only": True,
        "observation_provenance": provenance, "observation_start_utc": min(obs).isoformat(),
        "observation_end_utc": max(obs).isoformat(), "verified_bundles": bundles,
        "accepted_model_cycles": len(runs), "planned_model_cycles": len(planned),
        "conflicting_model_cycles": len(conflicts), "evaluation_start_init_utc": EVALUATION_START.isoformat(),
        "methods": METHODS, "models": MEMBERS, "scores": scores, "rainfall": rain,
        "temperature_dewpoint_consistency": consistency,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
