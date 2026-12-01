# Forecast revision and CRPS research — 1 December 2026

Research only. Source: pinned private `WAWP_Regime_Dependent_Model_Selection_Experiment_2026-11-25.zip`, SHA-256 `42822992bddf8b34b5039f3050bbb4240032b5c4bc2822171e9cd0fdd07c4ef8`. Its 20,223 heldout rows retain exact 00/12 UTC model initialization, valid time, family member forecasts and observations. This analysis reuses those already explored periods, not an independent prospective sample. The archived replay assumes eight hours of provider availability and cannot establish actual historical receipt time.

## Revision experiment

Match the exact same valid time, parameter and observation across successive 12-hour initializations, within each retained split. Require every core member on both cycles. No nearest-cycle substitutions or mixing missing feeds. Latest leads are +18 to +84 h (previous lead is 12 h longer). The four continuous variables use empirical-distribution CRPS; the six-hour rainfall targets >=1/5 mm use Brier because the retained regime artifact stores binary member exceedances, not the original numerical rainfall amounts. Wind direction is excluded from scalar CRPS. IFS members share a family prior; a 50/50 mixture of the latest and prior predictive distributions is a separate fixed sensitivity. It does not imply fourteen independent members. Also compare the point means using MAE. Report paired calendar-week bootstrap intervals (2,500 replicates, pointwise, no multiplicity correction) and lead-specific results. Repeated forecast targets are not independent events.

| Variable | June–August latest → mixed | November latest → mixed | Metric |
|---|---:|---:|---|
| Temperature | .8855 → .8773 | .7317 → .7189 | CRPS °C |
| Dew point | .8470 → .8328 | .5152 → .4999 | CRPS °C |
| QFF | .2841 → .2745 | .4149 → .4060 | CRPS hPa |
| Sustained wind | 2.4162 → 2.3831 | .9123 → .8904 | CRPS kt |
| Rain >=1 mm/6h | .01736 → .01654 | .08557 → .08206 | Brier |
| Rain >=5 mm/6h | .00787 → .00777 | .03976 → .03728 | Brier |

Continuous matched counts are 1,896 early (1,854 pressure) and 476 November; 359/360 and 87 distinct valid hours respectively. The mixed distribution modestly reduces CRPS overall, but point MAE changes little and temperature early slightly worsens. At the shortest lead, November pressure and wind CRPS are slightly worse with mixing. Do not smooth the default forecast or assume older information always helps. Absolute mean revision vs actual absolute point error has overall Spearman rho between -0.16 and +0.15 for continuous parameters; temporal stability is not a reliable accuracy proxy. Rain revision magnitude correlates with error but also with the event prevalence and forecast-vote level, so is descriptive, not an independent risk/confidence predictor.

At threshold .5, >=1 mm early mixing produces 23 hits/22 misses/12 false alarms vs latest 27/18/19 (CSI .404 vs .422); November 18/15/38 vs 20/13/47 (CSI .254 vs .250). Only 11/7 distinct wet valid times. >=5 mm has no hits in either period for either strategy, with only 3/4 distinct event times. Brier reductions alone do not justify a rainfall decision rule. No rainfall-calibration, alerts or TAF changes.

## CRPS as a metric versus a weight optimizer

Standard CRPS on a weighted empirical distribution uses `sum(w_i*abs(x_i-y)) - 0.5*sum(w_i*w_j*abs(x_i-x_j))`. A deterministic forecast is a point mass, whose CRPS equals absolute error. Thus for continuous probabilistic guidance, the score measures both spread and accuracy of the full distribution. The raw family-weighted distribution scores better than the point mean across all four variables and both retained periods; this does not establish probability calibration. Coverage, interval score, event-specific Brier/CSI and point MAE remain necessary. CRPS is not an individual deterministic-model probability score distinct from MAE.

The legacy optimizer collapses cases by `WITA_Target` with `aggfunc='first'`, which by itself does not enforce matched initialization/lead. Its threshold-weighted objective for some parameters is a discrete weighted Brier sum, not the standard scalar CRPS integral. Its circular-distance variant is not ordinary linear CRPS. Retain the legacy code untouched; do not reactivate its operational weights based on this experiment.

New sensitivity: fit by variable and lead band using June verified outcomes strictly before 1 July, equal total fitting weight per distinct valid hour, at least 40 distinct times and 15 dates. Solve empirical CRPS on the simplex; shrink the optimized weights halfway toward the family prior, without tuning. Freeze and test July–August and November separately; earlier historical observations outside the retained table are not used. Comparisons use the same complete cases (July–Aug n=1,614 for each continuous variable except QFF 1,593; November n=569). Temperature additionally compares the already frozen April–May lead and day/night weights, interpreted as distributions here and as original point means separately.

| Parameter | July–August raw → CRPS-weighted | November raw → CRPS-weighted | Change in CRPS (%) July–Aug / Nov |
|---|---:|---:|---:|
| Temperature | .9478 → .8609 | .7361 → .6815 | +9.2 / +7.4 |
| Dew point | .7588 → .7273 | .5191 → .4864 | +4.1 / +6.3 |
| QFF | .2641 → .2465 | .4138 → .4162 | +6.7 / -0.6 |
| Wind speed | 2.4912 → 2.0748 | .9198 → .9673 | +16.7 / -5.2 |

Positive percentage = lower loss. Temperature existing frozen day/night CRPS .8617/.6792, nearly the same as the new CRPS-weighted .8609/.6815. Existing point temperature MAE 1.1247/.9183 vs new 1.1144/.9085; differences are small, not a compelling reason to replace existing frozen candidates. QFF and wind transfer deteriorate in November. No optimization for binary events owing to sparse rainy cases. No calibrated distribution is claimed for corrected point forecasts.

## Decision

Keep CRPS for distribution verification, not a universal model ranking or automatic weighting policy. Record exact-cycle revisions separately as situational context; do not use stability to derive confidence. The 50/50 cycle mixture and CRPS objectives merit further prospective comparison before adoption, with raw-family, existing point-correction, and calibrated-distribution comparators matched by lead and observed regime. Current evidence does not justify operational changes. Use separate event Brier and contingency metrics for rainfall thresholds and paired chronological verification for any proposed promotion.

Reproduce privately: `PYTHONPATH=. python scripts/research_revision_crps.py <pinned-regime-archive.zip>`. Only aggregate scores, sample counts, fitted coefficients and timing diagnostics are emitted; source observations and model rows are not added to GitHub. The script includes per-lead and per-model revisions and paired uncertainty, and unit tests validate scoring, weight support and exact cycle matching.
