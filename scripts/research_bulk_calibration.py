"""Chronological station calibration comparisons on the archived fixed cohort."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from scripts import research_hybrid_calibration as hybrid
from scripts import research_multiyear_skill as multi


def support(frame, cutoff, days, minimum=40, min_dates=10):
    return (len(frame) >= minimum and frame.index.normalize().nunique() >= min_dates
            and frame.index.max() - frame.index.min() >= pd.Timedelta(days=days / 2))


def history(residuals, cutoff, days):
    return residuals.loc[(residuals.index < cutoff)
                         & (residuals.index >= cutoff - pd.Timedelta(days=days))]


def weighted_median(frame, cutoff, half_life):
    age = (cutoff - frame.index).total_seconds().to_numpy() / 86400
    weights = np.exp2(-age / half_life)
    values = frame.to_numpy()
    order = np.argsort(values, axis=0)
    cumulative = np.cumsum(weights[order], axis=0)
    index = (cumulative >= weights.sum() / 2).argmax(axis=0)
    return values[order[index, np.arange(values.shape[1])], np.arange(values.shape[1])]


def local_period(index):
    return (index.tz_convert('Asia/Makassar').hour // 6).to_numpy()


def predict(base, members, parameter, priors):
    """Replay each issuance; only strictly earlier verifying hours enter fits."""
    base = base.sort_values(['cutoff', 'valid', 'group']).reset_index(drop=True)
    x = base[list(members)].to_numpy(dtype=float)
    y = base.obs.to_numpy(dtype=float)
    valid = pd.DatetimeIndex(base.valid)
    cutoff_index = pd.DatetimeIndex(base.cutoff)
    groups = base.group.to_numpy()
    periods = local_period(valid)
    residuals = pd.DataFrame(y[:, None] - x, index=valid, columns=members)
    pooled = residuals.groupby(level=0).median().sort_index()
    by_lead = {g: residuals.loc[groups == g].groupby(level=0).median().sort_index()
               for g in base.group.unique()}
    raw = hybrid.aggregate(x, parameter)
    annual, seasonal = hybrid.prior_arrays(priors, members, valid)
    forecasts = {'raw': raw, 'annual': hybrid.aggregate(x + annual, parameter),
                 'seasonal': hybrid.aggregate(x + seasonal, parameter)}
    names = ('rolling14_lead', 'rolling30_lead', 'rolling60_lead', 'rolling30_pooled',
             'hybrid14', 'hybrid30', 'ew7_lead', 'ew14_lead', 'ew30_lead',
             'diurnal30_lead')
    active = {name: np.zeros(len(base), dtype=bool) for name in names}
    for name in names:
        forecasts[name] = raw.copy()
    for cutoff, indices in base.groupby('cutoff', sort=True).indices.items():
        positions = np.asarray(indices)
        common = history(pooled, cutoff, 30)
        if support(common, cutoff, 30, min_dates=15):
            forecasts['rolling30_pooled'][positions] = hybrid.aggregate(
                x[positions] + common.median().to_numpy(), parameter)
            active['rolling30_pooled'][positions] = True
        for group in np.unique(groups[positions]):
            idx = positions[groups[positions] == group]
            source = by_lead[group]
            for days in (14, 30, 60):
                recent = history(source, cutoff, days)
                name = f'rolling{days}_lead'
                fit_ok = support(recent, cutoff, days, min_dates=min(15, max(10, days // 2)))
                if days in (14, 30):
                    forecasts[f'hybrid{days}'][idx] = forecasts['seasonal'][idx]
                if not fit_ok:
                    continue
                bias = recent.median().to_numpy()
                forecasts[name][idx] = hybrid.aggregate(x[idx] + bias, parameter)
                active[name][idx] = True
                if days in (14, 30):
                    name = f'hybrid{days}'
                    forecasts[name][idx] = hybrid.aggregate(
                        x[idx] + .5 * bias + .5 * seasonal[idx], parameter)
                    active[name][idx] = True
                if days == 30:
                    # Shrink sparse local-hour estimates toward the lead-only fit.
                    for period in np.unique(periods[idx]):
                        sub = recent.loc[local_period(recent.index) == period]
                        j = idx[periods[idx] == period]
                        local_bias = bias
                        if support(sub, cutoff, 30, minimum=15, min_dates=10):
                            local_bias = .5 * bias + .5 * sub.median().to_numpy()
                            active['diurnal30_lead'][j] = True
                        forecasts['diurnal30_lead'][j] = hybrid.aggregate(x[j] + local_bias, parameter)
            # Equal-hour weighted median, bounded at 3 half-lives (min 30 days).
            for half_life in (7, 14, 30):
                days = max(30, 3 * half_life)
                recent = history(source, cutoff, days)
                if not support(recent, cutoff, days, min_dates=15):
                    continue
                bias = weighted_median(recent, cutoff, half_life)
                name = f'ew{half_life}_lead'
                forecasts[name][idx] = hybrid.aggregate(x[idx] + bias, parameter)
                active[name][idx] = True
    # Predeclared candidate per variable, chosen from the preceding study.
    candidate = 'rolling14_lead' if parameter in ('dewpoint', 'wind_speed') else 'rolling30_lead'
    for name in ('adaptive_binary', 'adaptive_shrink'):
        forecasts[name] = raw.copy()
        active[name] = np.zeros(len(base), dtype=bool)
    # The candidate is scored in shadow even when the gate would withhold it.
    candidate_loss = np.abs(forecasts[candidate] - y)
    raw_loss = np.abs(raw - y)
    gate_history = pd.DataFrame({'raw': raw_loss, 'candidate': candidate_loss}, index=valid)
    gate_history = gate_history.loc[active[candidate]].groupby(level=0).mean().sort_index()
    for cutoff, indices in base.groupby('cutoff', sort=True).indices.items():
        # Hold the skill decision for one complete UTC week. Fit freshness is
        # checked separately at each issue using the most recent matched truth.
        week = cutoff.normalize() - pd.Timedelta(days=cutoff.weekday())
        recent = history(gate_history, week, 30)
        previous = history(gate_history, week - pd.Timedelta(days=7), 30)
        if not (support(recent, week, 30, min_dates=15)
                and support(previous, week, 30, min_dates=15)):
            continue
        available = gate_history.index[gate_history.index < cutoff]
        if available.empty or cutoff - available.max() > pd.Timedelta(hours=48):
            continue
        skill = 1 - recent.candidate.mean() / max(recent.raw.mean(), 1e-10)
        preceding_skill = 1 - previous.candidate.mean() / max(previous.raw.mean(), 1e-10)
        positions = np.asarray(indices)
        idx = positions[active[candidate][positions]]
        for name, weight in (
            ('adaptive_binary', float(skill > .02 and preceding_skill > .02)),
            ('adaptive_shrink', .5 if 0 < skill <= .02 or (skill > .02 and preceding_skill <= .02)
             else float(skill > .02 and preceding_skill > .02)),
        ):
            forecasts[name][idx] = raw[idx] + weight * (forecasts[candidate][idx] - raw[idx])
            active[name][idx] = weight > 0
    return base, forecasts, active, candidate


def score(base, forecasts, active, mask):
    valid = pd.DatetimeIndex(base.loc[mask, 'valid'])
    y = base.loc[mask, 'obs'].to_numpy()
    if not len(y):
        return {'n': 0}
    out = {'n': len(y), 'hours': int(valid.nunique()),
           'dates': int(valid.normalize().nunique()), 'methods': {}}
    raw_loss = np.abs(forecasts['raw'][mask] - y)
    for name, forecast in forecasts.items():
        error = forecast[mask] - y
        daily = pd.DataFrame({'abs': np.abs(error), 'signed': error,
                              'sq': error ** 2, 'gain': raw_loss - np.abs(error)}, index=valid)
        # Duplicate valid times across forecasts receive equal combined weight.
        per_hour = daily.groupby(level=0).mean()
        metric = {'mae': float(per_hour['abs'].mean()), 'bias': float(per_hour.signed.mean()),
                  'rmse': float(np.sqrt(per_hour.sq.mean())), 'row_mae': float(daily['abs'].mean())}
        if name in active:
            metric['activity'] = float(active[name][mask].mean())
        blocks = per_hour.gain.groupby(per_hour.index.tz_localize(None).to_period('W-SUN')).agg(['sum', 'count'])
        if len(blocks) >= 8 and name != 'raw':
            draws = np.random.default_rng(20261202).integers(0, len(blocks), (1000, len(blocks)))
            gains = blocks['sum'].to_numpy()[draws].sum(1) / blocks['count'].to_numpy()[draws].sum(1)
            metric['gain_ci'] = np.quantile(gains, [.025, .975]).tolist()
        out['methods'][name] = metric
    return out


def report(base, forecasts, active, folds, candidate, parameter):
    results = {'gate_candidate': candidate, 'folds': {}, 'lead': {}, 'local_period': {}}
    selected = np.zeros(len(base), dtype=bool)
    for name, start, end in folds:
        a, b = pd.Timestamp(start, tz='UTC'), pd.Timestamp(end, tz='UTC')
        mask = ((base.valid >= a) & (base.valid < b) & (base.cutoff >= a) & (base.cutoff < b)).to_numpy()
        selected |= mask
        results['folds'][name] = score(base, forecasts, active, mask)
    results['overall'] = score(base, forecasts, active, selected)
    for group in base.group.unique():
        results['lead'][group] = score(base, forecasts, active, selected & (base.group == group).to_numpy())
    periods = local_period(pd.DatetimeIndex(base.valid))
    for period in range(4):
        results['local_period'][f'{period * 6:02d}-{period * 6 + 5:02d} WITA'] = score(
            base, forecasts, active, selected & (periods == period))
    if parameter == 'wind_speed':
        results['wind_ge_10kt'] = score(base, forecasts, active, selected & (base.obs >= 10).to_numpy())
    return results


def self_test():
    times = pd.date_range('2026-04-01', '2026-07-10', freq='6h', tz='UTC')
    base = pd.DataFrame({'A': 25., 'B': 27., 'obs': 28., 'valid': times,
                         'cutoff': times - pd.Timedelta(hours=12), 'group': '12-24h'})
    priors = {m: (b, dict.fromkeys(multi.SEASONS, b)) for m, b in [('A', 3.), ('B', 1.)]}
    data, pred, active, _ = predict(base, ('A', 'B'), 'temperature', priors)
    cutoff = pd.Timestamp('2026-07-01', tz='UTC')
    row = data.cutoff == cutoff
    assert pred['rolling30_lead'][row].item() == 28
    assert pred['ew14_lead'][row].item() == 28
    assert pred['adaptive_binary'][row].item() == 28
    perturbed = base.copy()
    perturbed.loc[perturbed.valid >= cutoff, 'obs'] = 40
    _, predicted, _, _ = predict(perturbed, ('A', 'B'), 'temperature', priors)
    for name in pred:
        assert np.allclose(pred[name][row], predicted[name][row]), name
    assert not active['rolling30_lead'][0]
    assert pred['adaptive_binary'][0] == pred['raw'][0]
    # Test recency weighting on nonconstant residuals.
    r = pd.DataFrame({'A': [0., 1., 9.]}, index=pd.DatetimeIndex([cutoff - pd.Timedelta(days=d) for d in (30, 20, 1)]))
    assert weighted_median(r, cutoff, 7).item() == 9
    print('PASS bulk chronology, weighted median, fallback and gating tests')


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
    d, audit = multi.load(args.db)
    obs, conflicts = hybrid.exact_observations(args.db, args.obs)
    runs, bundles = hybrid.original_runs(args.archive)
    frames = hybrid.original_cycle_frames(runs, obs)
    result = {'research_only': True, 'cohort': list(hybrid.TRANSFER), 'bundles': bundles,
              'runs': len(runs), 'observation_hours': len(obs), 'conflicts': conflicts,
              'archive_bytes': sum(p.stat().st_size for p in args.archive.glob('single-runs-*.zip')),
              'restored_db_bytes': args.db.stat().st_size,
              'audit': audit, 'exact': {}, 'continuous': {}, 'contract':
              'Original-cycle archive, fixed six-feed cohort; strict pre-init valid times; assumed historical availability, receipt timestamps unavailable for observations. Stitched stream has no exact lead information. Exploratory, previously examined dates.'}
    for parameter, frame in frames.items():
        priors = {}
        for member in hybrid.TRANSFER:
            sub = d[(d.model == member) & (d.time < pd.Timestamp('2026-01-01', tz='UTC'))].set_index('time')
            priors[member] = hybrid.fit_prior(sub['o_' + parameter] - sub['f_' + parameter])
        if frame.empty or any(p is None for p in priors.values()):
            raise ValueError(f'missing exact tests or priors for {parameter}')
        data, forecasts, active, candidate = predict(frame, hybrid.TRANSFER, parameter, priors)
        result['exact'][parameter] = report(data, forecasts, active, hybrid.EXACT_FOLDS, candidate, parameter)
        # Independent chronological annual folds on the stitched history.
        members, continuous, _ = multi.availability_cohort(d, parameter)
        result['continuous'][parameter] = {'members': members, 'folds': {}}
        for label, a, b in multi.FOLDS:
            cutoff = pd.Timestamp(a, tz='UTC')
            end = pd.Timestamp(b, tz='UTC')
            train = continuous[continuous.index < cutoff]
            fold_priors = {m: hybrid.fit_prior(train.obs - train[m]) for m in members}
            if not members or any(p is None for p in fold_priors.values()):
                continue
            # Warm up rolling/gate history before the fold without using the
            # annual/seasonal prior in gate decisions.
            source = continuous[(continuous.index >= cutoff - pd.Timedelta(days=180)) & (continuous.index < end)]
            data, forecasts, active, candidate = predict(hybrid.stream_frame(source), members, parameter, fold_priors)
            result['continuous'][parameter]['folds'][label] = score(
                data, forecasts, active, (data.valid >= cutoff).to_numpy())
        # Print compact summaries for the review; upload all aggregate details.
        compact = {label: {method: round(metric['mae'], 5) for method, metric in val.get('methods', {}).items()}
                   for label, val in result['exact'][parameter]['folds'].items()}
        compact['overall'] = {method: round(metric['mae'], 5) for method, metric in result['exact'][parameter]['overall']['methods'].items()}
        print('BULK_EXACT ' + json.dumps({'parameter': parameter, 'mae': compact}), flush=True)
        exact = result['exact'][parameter]
        print('BULK_DETAIL ' + json.dumps({'parameter': parameter,
              'overall': exact['overall'],
              'lead': {g: {'hours': s.get('hours', 0), 'mae': {m: round(v['mae'], 5) for m, v in s.get('methods', {}).items()}}
                       for g, s in exact['lead'].items()},
              'local_period': {g: {'hours': s.get('hours', 0), 'mae': {m: round(v['mae'], 5) for m, v in s.get('methods', {}).items()}}
                               for g, s in exact['local_period'].items()},
              'wind_ge_10kt': exact.get('wind_ge_10kt')}), flush=True)
        print('BULK_CONTINUOUS ' + json.dumps({'parameter': parameter, 'mae': {
            f: {m: round(v['mae'], 5) for m, v in s.get('methods', {}).items()}
            for f, s in result['continuous'][parameter]['folds'].items()}}), flush=True)
    result['compute_seconds'] = round(time.monotonic() - start, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print('BULK_SUMMARY ' + json.dumps({k: result[k] for k in ('cohort', 'bundles', 'runs', 'observation_hours', 'conflicts', 'archive_bytes', 'restored_db_bytes', 'compute_seconds')}), flush=True)


if __name__ == '__main__':
    main()
