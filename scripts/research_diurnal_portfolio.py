"""Archive-only diurnal adaptation, wind safeguards, weighting and CRPS replay."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from scripts import research_bulk_calibration as bulk
from scripts import research_hybrid_calibration as hybrid


def clip(values, parameter):
    return np.maximum(values, 0) if parameter == 'wind_speed' else values


def rows_by_hour(values, valid, mask):
    return pd.DataFrame(values[mask], index=valid[mask]).groupby(level=0).mean().sort_index()


def diurnal_members(base, members, parameter):
    """Reproduce the previous 30-day estimator and test full local-hour bias."""
    x = base[list(members)].to_numpy(dtype=float)
    y = base.obs.to_numpy(dtype=float)
    valid = pd.DatetimeIndex(base.valid)
    groups = base.group.to_numpy()
    periods = bulk.local_period(valid)
    residuals = pd.DataFrame(y[:, None] - x, index=valid)
    lead = {g: residuals.loc[groups == g].groupby(level=0).median().sort_index()
            for g in base.group.unique()}
    half, full = x.copy(), x.copy()
    active = np.zeros(len(base), dtype=bool)
    for cutoff, ii in base.groupby('cutoff', sort=True).indices.items():
        for group in np.unique(groups[ii]):
            idx = ii[groups[ii] == group]
            recent = bulk.history(lead[group], cutoff, 30)
            if not bulk.support(recent, cutoff, 30, min_dates=15):
                continue
            pooled_bias = recent.median().to_numpy()
            for period in np.unique(periods[idx]):
                j = idx[periods[idx] == period]
                local = recent.loc[bulk.local_period(recent.index) == period]
                local_bias = pooled_bias
                if bulk.support(local, cutoff, 30, minimum=15, min_dates=10):
                    local_bias = local.median().to_numpy()
                    active[j] = True
                half[j] = clip(x[j] + .5 * pooled_bias + .5 * local_bias, parameter)
                full[j] = clip(x[j] + local_bias, parameter)
    return x, half, full, active


def member_weights(errors):
    """Regularized inverse-MAE weighting on previously issued corrected members."""
    mae = errors.mean(axis=0).to_numpy()
    # Relative floor keeps the scheme dimensionless and discourages concentration.
    inverse = 1 / np.maximum(mae, max(.25 * mae.mean(), 1e-8))
    return .5 / len(mae) + .5 * inverse / inverse.sum()


def wind_guard(raw_members, forecast, mode):
    raw = raw_members.mean(axis=1)
    if mode == 'max10':
        scale = (raw_members.max(axis=1) < 10).astype(float)
    elif mode == 'mean_taper':
        scale = np.clip((9 - raw) / 4, 0, 1)
    elif mode == 'max_taper':
        scale = np.clip((10 - raw_members.max(axis=1)) / 4, 0, 1)
    else:
        raise ValueError(mode)
    # Attenuate downward corrections only; upward guidance stays intact.
    return raw + np.where(forecast < raw, scale, 1) * (forecast - raw)


def deterministic(base, members, parameter):
    base = base.sort_values(['cutoff', 'valid', 'group']).reset_index(drop=True)
    x, half, full, active = diurnal_members(base, members, parameter)
    raw, fixed, local = (a.mean(axis=1) for a in (x, half, full))
    y = base.obs.to_numpy()
    valid = pd.DatetimeIndex(base.valid)
    periods, groups = bulk.local_period(valid), base.group.to_numpy()
    candidates = np.column_stack((raw, fixed, local))
    losses = np.abs(candidates - y[:, None])
    # Each score refers to the forecast produced at its own earlier issuance.
    period_losses = {p: rows_by_hour(losses, valid, active & (periods == p)) for p in range(4)}
    member_losses = {g: rows_by_hour(np.abs(half - y[:, None]), valid, active & (groups == g))
                     for g in base.group.unique()}
    weights = np.full_like(x, 1 / len(members))
    choice = {30: np.ones(len(base), dtype=int), 60: np.ones(len(base), dtype=int)}
    for cutoff, ii in base.groupby('cutoff', sort=True).indices.items():
        week = cutoff.normalize() - pd.Timedelta(days=cutoff.weekday())
        for group in np.unique(groups[ii]):
            idx = ii[groups[ii] == group]
            past = bulk.history(member_losses[group], cutoff, 30)
            if bulk.support(past, cutoff, 30, min_dates=15):
                weights[idx] = member_weights(past)
        for period in np.unique(periods[ii]):
            j = ii[periods[ii] == period]
            for days in choice:
                past = bulk.history(period_losses[period], week, days)
                if not bulk.support(past, week, days, minimum=20, min_dates=15):
                    continue
                score = past.mean().to_numpy()
                winner = int(score.argmin())
                # Require >=2% improvement over the fixed half-shrunk candidate.
                if score[winner] < .98 * score[1]:
                    choice[days][j] = winner
    weighted = np.sum(half * weights, axis=1)
    rows = np.arange(len(base))
    selected_members = np.stack((x, half, full), axis=1)[rows, choice[60]]
    preds = {'raw': raw, 'diurnal_half': fixed, 'diurnal_full': local,
             'adaptive_hour30': candidates[rows, choice[30]],
             'adaptive_hour60': candidates[rows, choice[60]],
             'weighted_diurnal': weighted,
             'adaptive_weighted': np.sum(selected_members * weights, axis=1)}
    if parameter == 'wind_speed':
        for mode in ('max10', 'mean_taper', 'max_taper'):
            preds['guard_' + mode] = wind_guard(x, fixed, mode)
        preds['guard_adaptive_weighted'] = wind_guard(x, preds['adaptive_weighted'], 'max_taper')
    return base, preds, (x, half, weights, selected_members), active, choice


def distribution_scores(values, weights, obs, event_threshold=None):
    """Exact discrete weighted CRPS, interval and optional threshold metrics."""
    weights = np.asarray(weights, dtype=float)
    weights = weights / weights.sum()
    values = np.asarray(values, dtype=float)
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cumulative = np.cumsum(w)
    lower, upper = v[np.minimum(np.searchsorted(cumulative, [.1, .9]), len(v) - 1)]
    crps = np.dot(w, np.abs(v - obs)) - .5 * np.sum(w[:, None] * w[None, :] * np.abs(v[:, None] - v[None, :]))
    interval_score = upper - lower + 10 * max(lower - obs, 0) + 10 * max(obs - upper, 0)
    result = [max(0., float(crps)), float(lower <= obs <= upper), float(upper - lower), float(interval_score)]
    if event_threshold is not None:
        prob = float(w[v >= event_threshold].sum())
        result.append((prob - float(obs >= event_threshold)) ** 2)
    return result


def probabilistic(base, preds, member_data, parameter, active):
    """Compare raw/corrected ensembles with strictly pre-init empirical errors."""
    x, half, weights, selected = member_data
    y = base.obs.to_numpy()
    valid = pd.DatetimeIndex(base.valid)
    periods, groups = bulk.local_period(valid), base.group.to_numpy()
    event = 10 if parameter == 'wind_speed' else None
    cols = ['crps', 'interval80_coverage', 'interval80_width', 'interval80_score']
    if event is not None:
        cols.append('brier_ge10kt')
    equal = np.full(x.shape[1], 1 / x.shape[1])
    schemes = {'raw_members': (x, np.tile(equal, (len(x), 1))),
               'diurnal_members': (half, np.tile(equal, (len(x), 1))),
               'weighted_members': (half, weights),
               'adaptive_weighted_members': (selected, weights)}
    scores = {name: np.array([distribution_scores(a, w, o, event) for a, w, o in zip(values, ww, y)])
              for name, (values, ww) in schemes.items()}
    applied = {}
    # Empirical residuals from the corresponding as-issued point method, pooled
    # across valid hours within each lead, with local-period shrinkage if supported.
    for center in ('diurnal_half', 'adaptive_weighted'):
        name = center + '_residual'
        scores[name] = scores['raw_members'].copy()
        applied[name] = np.zeros(len(base), dtype=bool)
        signed = (y - preds[center])[:, None]
        by_lead = {g: rows_by_hour(signed, valid, active & (groups == g)) for g in base.group.unique()}
        for cutoff, ii in base.groupby('cutoff', sort=True).indices.items():
            for group in np.unique(groups[ii]):
                idx = ii[groups[ii] == group]
                past = bulk.history(by_lead[group], cutoff, 60)
                if not bulk.support(past, cutoff, 60, minimum=60, min_dates=20):
                    continue
                if cutoff - past.index.max() > pd.Timedelta(hours=48):
                    continue
                # A deterministic 21-member quantile approximation keeps storage bounded.
                q = (np.arange(21) + .5) / 21
                pooled = np.quantile(past.iloc[:, 0], q)
                for p in np.unique(periods[idx]):
                    local = past.loc[bulk.local_period(past.index) == p]
                    residuals = pooled
                    if bulk.support(local, cutoff, 60, minimum=20, min_dates=15):
                        residuals = .5 * pooled + .5 * np.quantile(local.iloc[:, 0], q)
                    j = idx[periods[idx] == p]
                    for row in j:
                        values = clip(preds[center][row] + residuals, parameter)
                        scores[name][row] = distribution_scores(values, np.full(21, 1 / 21), y[row], event)
                        applied[name][row] = True
    return scores, cols, applied


def paired_ci(delta, valid):
    by_hour = pd.Series(delta, index=valid).groupby(level=0).mean()
    blocks = by_hour.groupby(by_hour.index.tz_localize(None).to_period('W-SUN')).agg(['sum', 'count'])
    if len(blocks) < 8:
        return None
    draws = np.random.default_rng(20261202).integers(0, len(blocks), (1500, len(blocks)))
    return np.quantile(blocks['sum'].to_numpy()[draws].sum(1) / blocks['count'].to_numpy()[draws].sum(1), [.025, .975]).tolist()


def summarize(base, preds, prob, cols, applied, mask):
    report = bulk.score(base, preds, {}, mask)
    if not report['n']:
        return report
    valid = pd.DatetimeIndex(base.loc[mask, 'valid'])
    y = base.loc[mask, 'obs'].to_numpy()
    for name, forecast in preds.items():
        report['methods'][name]['gain_vs_diurnal_ci'] = paired_ci(
            np.abs(preds['diurnal_half'][mask] - y) - np.abs(forecast[mask] - y), valid)
    report['probability'] = {}
    for name, values in prob.items():
        scores = pd.DataFrame(values[mask], columns=cols, index=valid).groupby(level=0).mean()
        summary = {c: float(scores[c].mean()) for c in cols}
        summary['crps_gain_vs_raw_ci'] = paired_ci(prob['raw_members'][mask, 0] - values[mask, 0], valid)
        if name in applied:
            summary['activity'] = float(applied[name][mask].mean())
        report['probability'][name] = summary
    return report


def evaluate(base, members, parameter):
    base, preds, member_data, active, choice = deterministic(base, members, parameter)
    prob, cols, applied = probabilistic(base, preds, member_data, parameter, active)
    mask = np.zeros(len(base), dtype=bool)
    periods = bulk.local_period(pd.DatetimeIndex(base.valid))
    result = {'folds': {}, 'lead': {}, 'local_period': {}}
    for name, start, end in hybrid.EXACT_FOLDS:
        a, b = pd.Timestamp(start, tz='UTC'), pd.Timestamp(end, tz='UTC')
        m = ((base.valid >= a) & (base.valid < b) & (base.cutoff >= a) & (base.cutoff < b)).to_numpy()
        mask |= m
        result['folds'][name] = summarize(base, preds, prob, cols, applied, m)
    result['overall'] = summarize(base, preds, prob, cols, applied, mask)
    result['adaptive_choices'] = {str(days): {key: float(np.mean(c[mask] == i)) for i, key in enumerate(('raw', 'half', 'full'))}
                                  for days, c in choice.items()}
    for group in base.group.unique():
        result['lead'][group] = summarize(base, preds, prob, cols, applied, mask & (base.group == group).to_numpy())
    for period in range(4):
        result['local_period'][f'{period * 6:02d}-{period * 6 + 5:02d} WITA'] = summarize(
            base, preds, prob, cols, applied, mask & (periods == period))
    if parameter == 'wind_speed':
        for threshold in (6, 8, 10):
            result[f'obs_ge_{threshold}kt'] = summarize(base, preds, prob, cols, applied, mask & (base.obs >= threshold).to_numpy())
        # Detection metrics on the original common cohort, using forecasts alone.
        y = base.obs.to_numpy()[mask] >= 10
        valid = pd.DatetimeIndex(base.valid)[mask]
        result['wind_event'] = {'distinct_observed_ge10kt': int(valid[y].nunique()), 'methods': {}}
        for name, forecast in preds.items():
            event = forecast[mask] >= 10
            # Equal-hour fractional contingency, since several predictions may verify at one hour.
            a = pd.DataFrame({'hits': y & event, 'misses': y & ~event, 'false_alarms': ~y & event}, index=valid).groupby(level=0).mean().sum()
            result['wind_event']['methods'][name] = {k: float(v) for k, v in a.items()}
    return result


def self_test():
    times = pd.date_range('2026-04-01', '2026-07-15', freq='6h', tz='UTC')
    base = pd.DataFrame({'A': 25., 'B': 27., 'obs': 28., 'valid': times,
                         'cutoff': times - pd.Timedelta(hours=12), 'group': '12-24h'})
    data, preds, members, active, _ = deterministic(base, ('A', 'B'), 'temperature')
    cutoff = pd.Timestamp('2026-07-01', tz='UTC')
    row = (data.cutoff == cutoff).to_numpy()
    assert np.allclose(preds['diurnal_half'][row], 28)
    assert np.isclose(members[2].sum(axis=1), 1).all()
    priors = {m: (0., dict.fromkeys(hybrid.multi.SEASONS, 0.)) for m in ('A', 'B')}
    _, earlier, _, _ = bulk.predict(base, ('A', 'B'), 'temperature', priors)
    assert np.allclose(preds['diurnal_half'], earlier['diurnal30_lead'])
    prob, _, _ = probabilistic(data, preds, members, 'temperature', active)
    changed = base.copy()
    changed.loc[(changed.valid >= cutoff) & (changed.cutoff != cutoff), 'obs'] = 40
    changed_data, changed_preds, changed_members, changed_active, _ = deterministic(changed, ('A', 'B'), 'temperature')
    for name in preds:
        assert np.allclose(preds[name][row], changed_preds[name][row]), name
    changed_prob, _, _ = probabilistic(changed_data, changed_preds, changed_members, 'temperature', changed_active)
    for name in prob:
        assert np.allclose(prob[name][row], changed_prob[name][row]), name
    # Directly verify probability scoring and forecast-only safeguard.
    assert distribution_scores([0, 2], [.5, .5], 1)[0] == .5
    assert distribution_scores([3], [1], 0)[0] == 3
    assert np.allclose(wind_guard(np.array([[10., 8.], [2., 4.]]), np.array([4., 1.]), 'max10'), [9, 1])
    assert np.isfinite(prob['diurnal_half_residual']).all()
    print('PASS diurnal equivalence, chronology, weighting, safeguards and CRPS tests')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    for arg in ('db', 'archive', 'obs', 'out'):
        parser.add_argument('--' + arg, type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not all((args.db, args.archive, args.obs, args.out)):
        parser.error('all source paths and output required')
    start = time.monotonic()
    obs, conflicts = hybrid.exact_observations(args.db, args.obs)
    runs, bundles = hybrid.original_runs(args.archive)
    frames = hybrid.original_cycle_frames(runs, obs)
    data = {'research_only': True, 'cohort': list(hybrid.TRANSFER), 'bundles': bundles,
            'runs': len(runs), 'observation_hours': len(obs), 'conflicts': conflicts,
            'contract': 'Exact historic cycles; strict pre-init truth, assumed historic availability; fixed six-feed cohort; previously inspected development periods; 15 leads sampled every six hours.',
            'parameters': {}}
    for parameter, frame in frames.items():
        if frame.empty:
            raise ValueError(f'empty cohort: {parameter}')
        result = evaluate(frame, hybrid.TRANSFER, parameter)
        data['parameters'][parameter] = result
        def compact(report):
            return {'n': report['n'], 'hours': report.get('hours', 0),
                    'mae': {m: round(v['mae'], 5) for m, v in report.get('methods', {}).items()},
                    'crps': {m: round(v['crps'], 5) for m, v in report.get('probability', {}).items()}}
        print('PORTFOLIO ' + json.dumps({'parameter': parameter, 'overall': result['overall'],
              'folds': {k: compact(v) for k, v in result['folds'].items()},
              'local_period': {k: compact(v) for k, v in result['local_period'].items()},
              'lead': {k: compact(v) for k, v in result['lead'].items()},
              'choices': result['adaptive_choices'],
              'wind_subsets': {k: compact(v) for k, v in result.items() if k.startswith('obs_ge_')},
              'wind_event': result.get('wind_event')}, allow_nan=False), flush=True)
    data['compute_seconds'] = round(time.monotonic() - start, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    print('PORTFOLIO_SUMMARY ' + json.dumps({k: v for k, v in data.items() if k != 'parameters'}), flush=True)


if __name__ == '__main__':
    main()
