"""Paired forward-only pilot of regional predictors for hourly WAWP rainfall."""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.meteorological_contract import RAIN_EVENT_SHADOW_MM_H
from src.retrospective_calibration import WEIGHTS, EVALUATION_START
from src.retrospective_verification import CORE, forecast_value, observation_at
from importlib import import_module

profiles = import_module("05_wawp_rain_profiles")
LEADS = profiles.LEADS
LOCAL = timezone(timedelta(hours=8))
BASE_COLUMNS = (
    "family_mean_log_rain", "family_wet_vote_01", "family_wet_vote_15",
    "family_rain_spread", "ifs025_log_rain", "hour_sin", "hour_cos",
    "year_sin", "year_cos", "lead_hours", "ifs025_cape_log",
    "ifs025_surface_rh", "ifs025_eastward_wind_10m",
)
QPF_COLUMNS = BASE_COLUMNS[:10]
SURFACE_COLUMNS = BASE_COLUMNS[10:]
DRIVER_COLUMNS = ("k_index_c", "pwat_mm", "rh700_500_mean_pct", "eastward_wind_925_m_s")
MIN_TRAIN_PAIRS = 100
MIN_TRAIN_DAYS = 15
MIN_TRAIN_WET_DAYS = 10
L2_C = 0.1
EPS = 1e-6


def dewpoint(temp, rh):
    """Magnus approximation, °C and percent, liquid-water convention."""
    a, b = 17.625, 243.04
    g = np.log(rh / 100.0) + a * temp / (b + temp)
    return b * g / (a - g)


def eastward_wind(speed, direction):
    # Meteorological direction describes where the wind comes from.
    # Eastward is an approximate onshore component for this west-facing coast.
    return -speed * np.sin(np.deg2rad(direction))


def column_features(payload, lead):
    values = {field: profiles.payload_value(payload, field, lead, unit)
              for field, unit in profiles.UNITS.items()}
    t850, t700, t500 = [values[f"temperature_{p}hPa"] for p in (850, 700, 500)]
    rh850, rh700, rh500 = [values[f"relative_humidity_{p}hPa"] for p in (850, 700, 500)]
    pwat = values["total_column_integrated_water_vapour"]
    speed, direction = values["wind_speed_925hPa"], values["wind_direction_925hPa"]
    ki = None
    if None not in (t850, t700, t500, rh850, rh700):
        ki = (t850 - t500) + dewpoint(t850, rh850) - (t700 - dewpoint(t700, rh700))
    rhmid = None if None in (rh700, rh500) else (rh700 + rh500) / 2
    u925 = None if None in (speed, direction) else eastward_wind(speed, direction)
    return [ki, pwat, rhmid, u925]


def baseline_features(payloads, lead, valid):
    rain = [forecast_value(p, lead, "precipitation") for p in payloads]
    if None in rain:
        return None
    ifs = payloads[CORE.index(profiles.MODEL)]
    cape = profiles.payload_value(ifs, "cape", lead, "J/kg")
    rh = profiles.payload_value(ifs, "relative_humidity_2m", lead, "%")
    wind = profiles.payload_value(ifs, "wind_speed_10m", lead, "kn")
    direction = profiles.payload_value(ifs, "wind_direction_10m", lead, "°")
    if None in (cape, rh, wind, direction) or cape < 0:
        return None
    rain = np.array(rain)
    daily = 2 * np.pi * valid.astimezone(LOCAL).hour / 24
    annual = 2 * np.pi * (valid.astimezone(LOCAL).timetuple().tm_yday - 1) / 365.25
    mean = np.dot(rain, WEIGHTS)
    return [np.log1p(mean), np.dot(rain >= 0.1, WEIGHTS),
            np.dot(rain >= RAIN_EVENT_SHADOW_MM_H, WEIGHTS),
            np.sqrt(np.dot((rain - mean) ** 2, WEIGHTS)),
            np.log1p(rain[CORE.index(profiles.MODEL)]),
            np.sin(daily), np.cos(daily), np.sin(annual), np.cos(annual), lead,
            np.log1p(cape), rh, eastward_wind(wind, direction)]


def build_panel(inputs):
    obs, cycles, audit = profiles.load_cohort(inputs)
    records, status, failures = [], Counter(), Counter()
    for init, payloads in cycles.items():
        path = profiles.profile_path(inputs / "profiles", init)
        payload = None
        if path.exists():
            rec, payload = profiles.load_profile(path, init, payloads[CORE.index(profiles.MODEL)])
            status[rec["status"]] += 1
            if rec["status"] != "accepted":
                failures[rec.get("reason", rec["status"])] += 1
        else:
            status["not_collected"] += 1
        for lead in LEADS:
            valid = init + timedelta(hours=lead)
            rain = observation_at(obs, valid, "precipitation")
            base = baseline_features(payloads, lead, valid)
            if rain is None or base is None:
                continue
            driver = column_features(payload, lead) if payload is not None else [None] * len(DRIVER_COLUMNS)
            records.append((init, valid, int(rain >= RAIN_EVENT_SHADOW_MM_H),
                            np.array(base, dtype=float), np.array(driver, dtype=float)))
    if not records:
        raise ValueError("No eligible baseline cases")
    audit["profile_cycles"] = dict(status)
    audit["profile_failure_reasons"] = dict(failures)
    return records, audit


def support(y, days, mask):
    return {"pairs": int(mask.sum()), "wet_pairs": int(y[mask].sum()),
            "days": int(np.unique(days[mask]).size),
            "wet_days": int(np.unique(days[mask & (y == 1)]).size)}


def enough(s):
    return (s["pairs"] >= MIN_TRAIN_PAIRS and s["days"] >= MIN_TRAIN_DAYS
            and s["wet_days"] >= MIN_TRAIN_WET_DAYS and s["wet_pairs"] < s["pairs"])


def classifier(x, y, train):
    # Identical transformation, penalty and label samples for both models.
    return make_pipeline(StandardScaler(), LogisticRegression(C=L2_C, max_iter=1000)).fit(x[train], y[train])


def replay(records):
    init = np.array([int(r[0].timestamp()) for r in records])
    valid = np.array([int(r[1].timestamp()) for r in records])
    days = np.array([r[1].astimezone(LOCAL).date().toordinal() for r in records])
    y = np.array([r[2] for r in records])
    base = np.stack([r[3] for r in records])
    driver = np.stack([r[4] for r in records])
    complete = np.isfinite(driver).all(axis=1)
    full = np.column_stack((base, driver))
    # Freeze every seven-day UTC issue cohort. Train on elapsed outcomes only,
    # ending at least one hour prior to the first initialization in that cohort.
    origin = int(EVALUATION_START.timestamp())
    week = np.floor_divide(init - origin, 7 * 86400)
    prediction = np.full((len(y), 7), np.nan)
    fits = []
    for k in np.unique(week[week >= 0]):
        start = origin + int(k) * 7 * 86400
        past = (init < start) & (valid <= start - 3600)
        matched = past & complete
        train_full = support(y, days, past)
        train_match = support(y, days, matched)
        if not enough(train_full):
            continue
        test = week == k
        baseline = classifier(base, y, past)
        prediction[test, 3] = baseline.predict_proba(base[test])[:, 1]
        prediction[test, 4] = prediction[test, 3]
        qpf = classifier(base[:, :len(QPF_COLUMNS)], y, past)
        prediction[test, 5] = qpf.predict_proba(base[test, :len(QPF_COLUMNS)])[:, 1]
        prediction[test, 6] = base[test, 2]
        if enough(train_match):
            same = test & complete
            if same.any():
                comparison = classifier(base, y, matched)
                hybrid = classifier(full, y, matched)
                prediction[same, 0] = base[same, 2]
                prediction[same, 1] = comparison.predict_proba(base[same])[:, 1]
                prediction[same, 2] = hybrid.predict_proba(full[same])[:, 1]
                prediction[same, 4] = prediction[same, 2]
        fits.append({"first_init_utc": datetime.fromtimestamp(start, timezone.utc).isoformat(),
                     "baseline_training": train_full, "matched_training": train_match})
    return y, valid, days, prediction, complete, fits


def measures(y, p):
    log_p = np.clip(p, EPS, 1 - EPS)
    return {"brier": float(np.mean((p - y)**2)),
            "log_loss": float(np.mean(-y * np.log(log_p) - (1 - y) * np.log1p(-log_p))),
            "mean_probability": float(p.mean()), "observed_frequency": float(y.mean())}


def reliability(y, p):
    # Keep explicit bin support; sparse wet samples must remain visible.
    edges = np.array([0, .025, .05, .10, .20, .40, .60, 1.000001])
    bins = np.digitize(p, edges[1:-1])
    return [{"lower": float(edges[i]), "upper": float(min(edges[i + 1], 1)),
             "pairs": int(mask.sum()), "wet_pairs": int(y[mask].sum()),
             "mean_probability": float(p[mask].mean()) if mask.any() else None,
             "observed_frequency": float(y[mask].mean()) if mask.any() else None}
            for i in range(len(edges) - 1) for mask in [bins == i]]


def paired_skill(y, base, candidate, days, block_days=7):
    # Paired valid-time blocks retain repeated cycles and temporal clustering.
    losses = np.column_stack(((base - y)**2, (candidate - y)**2))
    blocks = np.floor_divide(days - days.min(), block_days)
    sums = np.stack([losses[blocks == b].sum(axis=0)
                     for b in np.unique(blocks)])
    observed = losses.mean(axis=0)
    skill = float(1 - observed[1] / observed[0]) if observed[0] else None
    interval = None
    if len(sums) >= 8:
        rng = np.random.default_rng(20261207 + block_days)
        draws = sums[rng.integers(len(sums), size=(4000, len(sums)))].sum(axis=1)
        values = 1 - draws[:, 1] / draws[:, 0]
        interval = np.quantile(values[np.isfinite(values)], [0.025, 0.975]).tolist()
    return {"bss": skill, "block_days": block_days, "nonempty_blocks": len(sums), "ci95": interval}


def summarize(y, valid, days, prediction, complete, fits):
    all_rows = np.ones(len(y), dtype=bool)
    result = {"baseline_overlap": support(y, days, all_rows),
              "driver_overlap": support(y, days, complete), "fits": fits}
    for name, cols, names in [
        ("matched", [0, 1, 2], ["raw_family_vote", "recalibrated_qpf_context", "regional_hybrid"]),
        ("full_service_replay", [3, 4], ["baseline_fallback", "hybrid_or_baseline"]),
        ("surface_only", [6, 5, 3], ["raw_family_vote", "calibrated_qpf", "qpf_plus_surface_environment"]),
    ]:
        good = np.isfinite(prediction[:, cols]).all(axis=1)
        section = support(y, days, good)
        if good.any():
            section.update(
                unique_valid_hours=int(np.unique(valid[good]).size),
                unique_wet_hours=int(np.unique(valid[good & (y == 1)]).size),
                first_valid_utc=datetime.fromtimestamp(int(valid[good].min()), timezone.utc).isoformat(),
                last_valid_utc=datetime.fromtimestamp(int(valid[good].max()), timezone.utc).isoformat(),
                scores={n: measures(y[good], prediction[good, c]) for c, n in zip(cols, names)},
                reliability={n: reliability(y[good], prediction[good, c]) for c, n in zip(cols, names)},
            )
            for block in (7, 14, 30):
                section[f"paired_bss_{block}d"] = paired_skill(
                    y[good], prediction[good, cols[-2]], prediction[good, cols[-1]], days[good], block)
            section["periods"] = {}
            months = np.array([datetime.fromtimestamp(int(t), LOCAL).month for t in valid])
            for label, month_group in (("May-Jun", (5, 6)), ("Jul-Sep", (7, 8, 9)), ("Oct-Nov", (10, 11))):
                subset = good & np.isin(months, month_group)
                if subset.any():
                    section["periods"][label] = {
                        **support(y, days, subset),
                        "scores": {n: measures(y[subset], prediction[subset, c]) for c, n in zip(cols, names)}
                    }
        result[name] = section
    result["driver_availability_by_feature"] = {}
    # An all-fallback replay cannot estimate the value of upper-air predictors.
    hybrid_scored = int(np.isfinite(prediction[:, 2]).sum())
    result["full_service_replay"]["hybrid_scored_pairs"] = hybrid_scored
    if not hybrid_scored:
        result["full_service_replay"]["interpretation"] = "All cases use baseline fallback; no profile benefit is estimable."
        for block in (7, 14, 30):
            result["full_service_replay"].pop(f"paired_bss_{block}d", None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records, audit = build_panel(args.inputs)
    y, valid, days, prediction, complete, fits = replay(records)
    result = summarize(y, valid, days, prediction, complete, fits)
    driver = np.stack([row[4] for row in records])
    for col, field in enumerate(DRIVER_COLUMNS):
        result["driver_availability_by_feature"][field] = support(
            y, days, np.isfinite(driver[:, col]))
    result.update(
        contract="wawp-regional-rain-replay-v1", threshold_mm_h=RAIN_EVENT_SHADOW_MM_H,
        initialization_leads=[12, 24], source_audit=audit, baseline_columns=BASE_COLUMNS,
        regional_columns=DRIVER_COLUMNS, qpf_columns=QPF_COLUMNS,
        surface_columns=SURFACE_COLUMNS, regularization_C=L2_C,
        interpretation="Exploratory provider-cycle replay. Original issued TITAN probabilities and actual historical receipt not certified.",
    )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False))
    print(json.dumps({k: result[k] for k in ("source_audit", "baseline_overlap", "driver_overlap", "matched", "full_service_replay", "surface_only")}, indent=2))


if __name__ == "__main__":
    main()
