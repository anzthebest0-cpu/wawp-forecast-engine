"""Retrospective RMM and afternoon lightning contrast in two Kolaka grid cells."""
import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd


SITES = {"WAWP": "R1713_C6030", "Pomalaa": "R1716_C6032"}
MONTH_WEIGHTS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]) / 365.25
YEARS = np.arange(2014, 2026)


def load_afternoons(bundle):
    with zipfile.ZipFile(bundle) as archive:
        data = archive.read("inputs/Hourly_2014_Oct2026.npz")
    with np.load(io.BytesIO(data), allow_pickle=False) as p:
        utc = pd.to_datetime(p["UTC_start"], utc=True)
        if not (utc.to_series().diff().dropna() == pd.Timedelta(hours=1)).all():
            raise ValueError("Hourly panel contains duplicated or discontinuous timestamp keys")
        local = utc.tz_convert("Asia/Makassar")
        flags = p["presence"]
        mask = p["valid_time_mask"]
        cells = list(p["cell_ids"])
        if flags.dtype != bool or mask.dtype != bool or flags.shape != (len(utc), len(cells)):
            raise ValueError("Unexpected lightning panel schema")
        obs = pd.DataFrame({s: flags[:, cells.index(c)] for s, c in SITES.items()}, index=local)
        obs["covered"] = mask
        obs = obs.loc[local.hour.isin(range(12, 18)) & local.year.isin(YEARS)]
        days = obs.groupby(obs.index.tz_localize(None).normalize())
        complete = days["covered"].sum().eq(6)
        afternoons = days[list(SITES)].max().loc[complete]
        audit = {"panel_sha256": hashlib.sha256(data).hexdigest(), "grid_cells": len(cells),
                 "calendar_hours": len(utc), "valid_hours": int(mask.sum()),
                 "missing_hours_indices": np.flatnonzero(~mask).tolist(),
                 "complete_afternoons": int(complete.sum())}
    return afternoons, audit


def read_rmm(path):
    r = pd.read_csv(path, sep=r"\s+", skiprows=2, header=None, usecols=range(7),
                    names=["year", "month", "day", "rmm1", "rmm2", "phase", "amplitude"])
    r.index = pd.DatetimeIndex(pd.to_datetime(r[["year", "month", "day"]]))
    if r.index.has_duplicates:
        raise ValueError("Duplicate RMM dates")
    ok = r.phase.between(1, 8) & r.amplitude.between(0, 100) & r.rmm1.abs().lt(100) & r.rmm2.abs().lt(100)
    return r.loc[ok]


def risks(totals):
    # Last dimensions are calendar month, exposure group, and [events, days].
    num, den = totals[..., 0], totals[..., 1]
    rates = np.divide(num, den, out=np.full(num.shape, np.nan), where=den > 0)
    return (rates * MONTH_WEIGHTS[:, None]).sum(axis=-2)


def calendar_block_intervals(frame, site):
    """Resample contiguous calendar days, including excluded exposure states."""
    if not (frame.index.to_series().diff().dropna() == pd.Timedelta(days=1)).all():
        raise ValueError("Block sensitivity requires contiguous daily coverage")
    n = len(frame)
    daily = np.zeros((n, 12, 2, 2), dtype=int)
    included = frame["group"].ge(0)
    rows = np.flatnonzero(included)
    where = (rows, frame.index.month[included] - 1, frame.loc[included, "group"])
    daily[where + (0,)] = frame.loc[included, site]
    daily[where + (1,)] = 1
    intervals = {}
    for length in (15, 30):
        # Circular blocks preserve the sample size; at most one wrap per block.
        prefix = np.concatenate([daily[:1] * 0, daily, daily[:length]]).cumsum(axis=0)
        sums = prefix[length:n + length] - prefix[:n]
        full, remainder = divmod(n, length)
        rng = np.random.default_rng(20261207 + length)
        diffs = []
        for _ in range(2000):
            draw = rng.integers(n, size=full)
            total = sums[draw].sum(axis=0)
            if remainder:
                start = rng.integers(n)
                total += prefix[start + remainder] - prefix[start]
            diffs.append(np.diff(risks(total)).item())
        usable = np.asarray(diffs)[np.isfinite(diffs)]
        intervals[str(length)] = {"valid": len(usable), "draws": len(diffs),
                                  "ci": np.quantile(usable, [.025, .975]).tolist()}
    return intervals


def contrast(frame, site):
    days = frame.loc[frame["group"].ge(0)]
    counts = np.zeros((len(YEARS), 12, 2, 2), dtype=int)
    for (year, month, group), part in days.groupby([days.index.year, days.index.month, "group"]):
        counts[year - YEARS[0], month - 1, group] = [part[site].sum(), len(part)]
    total = counts.sum(axis=0)
    estimated = risks(total)
    if not np.isfinite(estimated).all():
        raise ValueError("Empty calendar-month exposure stratum")
    rng = np.random.default_rng(20261207)
    draws = rng.integers(0, len(YEARS), size=(4000, len(YEARS)))
    reps = risks(counts[draws].sum(axis=1))
    differences = reps[:, 1] - reps[:, 0]
    usable = differences[np.isfinite(differences)]
    loo = risks(total - counts)
    subperiods = {label: np.diff(risks(c.sum(axis=0))).item() for label, c in
                  [("2014_2020", counts[:7]), ("2021_2025", counts[7:])]}
    subperiods = {label: value if np.isfinite(value) else None for label, value in subperiods.items()}
    return {"weak_events_days": total.sum(axis=0)[0].tolist(),
            "active_p45_events_days": total.sum(axis=0)[1].tolist(),
            "standardized_weak": estimated[0], "standardized_active_p45": estimated[1],
            "delta": estimated[1] - estimated[0], "year_bootstrap_ci": np.quantile(usable, [.025, .975]).tolist(),
            "bootstrap_valid": len(usable), "bootstrap_draws": len(draws),
            "leave_one_year_out_delta_range": [np.diff(loo, axis=1).min(), np.diff(loo, axis=1).max()],
            "split_period_delta": subperiods,
            "calendar_block_sensitivity": calendar_block_intervals(frame, site),
            "calendar_month_events_days_weak_then_active": total.tolist()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lightning_bundle", type=Path)
    p.add_argument("bom_rmm", type=Path)
    args = p.parse_args()
    afternoons, audit = load_afternoons(args.lightning_bundle)
    r = read_rmm(args.bom_rmm)
    paired = afternoons.join(r[["phase", "amplitude"]], how="inner")
    if len(paired) != len(afternoons):
        raise ValueError("Incomplete RMM coverage of eligible 2014–2025 afternoons")
    active = paired.phase.isin([4, 5]) & paired.amplitude.ge(1)
    weak = paired.amplitude.lt(1)
    paired["group"] = np.select([weak, active], [0, 1], default=-1)
    active_dates = paired.index[active]
    runs = 1 + int((active_dates.to_series().diff().dropna() > pd.Timedelta(days=1)).sum()) if len(active_dates) else 0
    audit.update(rmm_sha256=hashlib.sha256(args.bom_rmm.read_bytes()).hexdigest(),
                 rmm_last_date=str(r.index.max().date()), matched_all_days=len(paired),
                 excluded_other_active_days=int((~weak & ~active).sum()), consecutive_active_p45_spells=runs)
    print(json.dumps({"audit": audit, "sites": {s: contrast(paired, s) for s in SITES}}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
