# Prospective WAWP shadow experiment

This experiment is separate from the raw-model dashboard, rolling database, operational forecasts, and TAF. It never updates operational weights or enables calibration in production. It samples explicit 00/12 UTC model initializations after an eight-hour allowance, at approximately 16:20/04:20 WITA. A delayed or manual run uses the latest eligible cycle; already issued forecasts are not replaced. Actual issue timestamps and receipt-relative lead times are stored, and past targets (including partially elapsed rain windows) are excluded.

## Predeclared candidates

The seven-model core is CMA, IFS 0.25°, IFS 9 km, GFS, ICON, ARPEGE, and UKMO. The related IFS members share one family's baseline weight. The two optional models are tested independently, not automatically added to production.

| Observation/target | Candidates | Baselines |
| --- | --- | --- |
| Temperature | Quantile mapping, core and core + GEM | Paired raw core, same-cohort raw, same-hour persistence |
| MSL pressure (AWOS QFF) | Median bias, core and core + JMA | Same |
| Dew point | MAE-weighted blend, core and core + JMA | Same |
| Wind speed | Mean bias, core | Same |
| Wind direction | Circular MAE-weighted blend, core | Same |
| Six-hour rain >= 1 mm | Raw family-weighted model exceedance fraction only | Same-cohort raw and same-hour persistence |

All continuous candidates compare rolling 14- and 30-day fitting windows by initialization-relative lead band (12–24, 30–48, 54–72, and 78–96 hours, sampled every six hours). Fit outcomes must precede the initialization. At least 40 complete paired rows, at least 70% distinct-day coverage, and an observation within 48 hours are required. Missing models, observations, or inadequate fitting support withhold the applicable candidate; the remaining available raw baselines are retained. The rain exceedance fraction is not a calibrated probability, and rain verification uses Brier score with event counts. Other targets use MAE (circular for direction). Persistence comparisons are separately paired on available observations. Archive data acquired before actual issuance may be used for fitting, but no future observation or retroactive forecast can enter the prospective scores.

## Storage and observation maintenance

Within the existing private archive root, `shadow-research/source` contains one original-byte compressed model-source bundle per cycle, `shadow-research/forecasts` contains immutable SHA-256-addressed forecasts, and `shadow-research/verification` holds dated score snapshots. Historical training downloads are limited to the recent 34-day input window; only status counts are uploaded as a temporary GitHub Actions artifact. The source and forecast are checksum-verified on readback. A 1 GiB free-space gate withholds a new run if storage is low. No operational data is deleted, re-encoded, or overwritten.

Keep the station's original `000HLY.YYYYMM.dat` file in `awos-inbox` updated as new hours become available. Replace/update the matching monthly file rather than uploading a duplicate with the same name. The workflow reads it at each run; it cannot independently fetch observations from AWOS. Calibration pauses when observations are stale; verification remains pending for missing observed hours. A new monthly file is needed when the reporting month changes.

## Bounded exact-cycle acquisition recovery

Before the first immutable bundle is published, the collector may make one
additional pass for at most three missing **core** models after a 60-second
pause. Only transport errors, insufficient primary data and clearly missing
provider runs qualify; incorrect units, time axes, malformed payloads and
other permanent request errors do not. The same explicit UTC initialization
and validation contract apply. Successful first-pass bytes are never fetched
again. A 429 stops the whole acquisition immediately, including recovery.
Each retried model's first failure is retained in the private source manifest;
the public status reports model identities, acceptance status and recovery
counts only. Old source manifests remain readable. If recovery fails, the
original complete-core research gate still withholds affected forecasts.
Already frozen cycles and issued forecasts are never rewritten or backfilled.
This improves resilience to short-lived provider gaps, not sustained upstream
outages. No operational collection, model weighting, storage trial or TAF changes.

## Review

Adaptive west-sector research: on the hourly 9–96h grid, compare same-local-hour 30-day observed frequency (minimum 15 distinct hourly labels, strict pre-initialization cutoff) and fixed 25% raw family vote + 75% frequency for 225–315° wind at >=2 kt. Calm valid observed speed is a non-event; missing speed or qualifying speed with missing direction is unknown. All seven model feeds and recent AWOS required. Brier verification on paired raw/frequency/blend rows; no calibrated warning probability or deterministic TAF shift. Historical month climatology remains a retrospective benchmark, not bundled station data in the public repository. Visibility is excluded.

Add a distinct 14-day diurnal temperature-minus-dewpoint spread candidate for 19–07 WITA, hourly 9–96 h bands; preserve exact paired raw spread and same-hour persistence strictly before initialization. Both constituent fields must be valid, nonnegative spread, and all seven members available. This is a derived near-saturation research diagnostic, **not a fog or visibility forecast**. No visibility, TAF or operational output changes.

Expanded April–November replay follow-up: retain all existing wind candidates and add a distinct 14-day local-hour-conditioned wind-speed correction on the hourly 9–24/25–48/49–72/73–96 h grid. Training and verification use those hourly bands rather than the earlier six-hour sample. Each candidate row embeds its own exact paired raw seven-model baseline. Missing/stale observations or inadequate training withhold the candidate; old archives remain readable. No operational wind or TAF changes.

November 25 retrospective follow-up: add core-only local-hour-conditioned mean bias candidates for pressure (21/14/7/7 days by the four lead bands) and dew point (14 days across bands). The bias is half all-hour and half matching local-hour when at least 12 matching rows exist, otherwise all-hour. Prior candidates and immutable forecasts remain valid and unchanged. The retrospective improvement is not proof of prospective skill; no automatic promotion.

## Integrated portfolio — fixed prospective comparison

The integrated backtest of November 25 found reductions in mean absolute errors for
dew point, QFF, and wind speed, but deterioration on some wet cases. Run three
simultaneous research variants on identical seven-core complete vectors:

| Variant | Definition |
| --- | --- |
| Raw | Unchanged family-equal temperature, Td, QFF, 10-minute wind speed, circular wind direction and raw six-hour rain ≥1 mm vote. |
| Corrected | Td 14-day diurnal bias, QFF 21/14/7/7-day diurnal bias, hourly wind speed 14-day diurnal bias; keep other fields raw. Bound Td by temperature, withhold physically inconsistent raw vectors. |
| Guarded | Use corrected variant unless the **forecast-side** six-hour raw family vote is ≥0.5, then use raw. This is an exploratory comparison, not an operational safety rule or an alert. |

Integrated vectors use the six-hour grid only where all six fields are available
and the full precipitation target interval lies in the future at actual final
issuance. Every vector records fit availability, training timestamps/counts,
individual fallback, cap and guard state. If a fit is ineligible, the affected
field falls back to raw and is marked inactive. The optional west-sector
diagnostic retains the short-lead 25/75 blend and raw at longer leads, and the
standalone climate/sector candidates continue to be scored separately. No
additional model acquisitions, checkpoint storage, or operational data changes.
Existing immutable archives are never retroactively populated with new vectors.

The private verification snapshot compares all three variants on a common complete
observational vector, overall and by lead band and **observed** wet/dry regime.
Observed rain ≥1 mm in the complete six-hour window defines wet for verification
only. It records paired MAE, circular MAE, Brier, guard contingencies, fit
coverage, and joint two-/three-variable improvement counts. Common missing
observations stay pending; event pair counts are not independent storms.
Earliest sample review requires 30 distinct verified UTC dates and 20 distinct
wet valid times **with all three fitted corrections active**. These are
research review minima, not evidence of sufficient skill or approval to promote.
The workflow's temporary status artifact contains only aggregate counts, not
predictions or measurement values. Original prospective runs before this
policy remain readable and eligible for their existing separate scores.

Inspect actual source coverage, candidate eligibility, and paired scores on an independent prospective period (initial review after at least 30 days, longer if rain events or matched samples are insufficient). Consider actual receipt lead and weather regimes; do not promote solely on aggregate retrospective rankings. No automatic promotion, TAF generation, gust calibration, or operational warning decision is authorized by this workflow.

## Frozen temperature portfolio (30 November follow-up)

The November 25 combined-temperature study found overlapping, not additive,
benefits from IFS 9 km substitution and day/night model weighting. Keep the
two IFS feeds and test five temperature-only variants on identical original
seven-core cases: raw dual family, raw 9 km family, frozen dual day/night,
frozen 9 km day/night, and frozen dual weights with the two IFS weights
transferred to the 9 km feed. Total family prior is conserved; the actual
fitted family weight is conserved in the transfer sensitivity. The other
weights are unchanged in the latter variant. There is no optimization,
automatic selection or operational recalibration.

The fixed coefficients in `src/temperature_shadow_weights.json` are the
16 primary-grid April–May fit records from the validated combined
temperature study (SHA-256 recorded in the file). The fit uses equal
weight per distinct valid time, 50% family prior and 50% normalized
inverse MAE, by lead band and WITA day/night (07–18 vs 19–06).
They are frozen before this prospective comparison, never refit using
new verification. The versioned coefficient file and digest must not be
changed in place; create a new contract for a later study.

Match the retrospective six-hour grid (+18/+24h then +30–96h), complete
core temperature and raw rain forecast, and only full six-hour intervals
after actual final issue. Preserve the existing AWOS freshness quality
gate even for fixed coefficients. Missing core members or stale AWOS
withhold the applicable temperature portfolio vector, not fabricate it.
The private immutable forecast record stores the same-cycle member
values, all five outputs, coefficient hash and receipt-relative lead.
Older archives remain valid; never retroactively add predictions.

Verification uses common observed temperature, by lead, WITA day/night
and observed wet/dry/unknown regime. It records MAE and bias with
unique valid-time and date counts. Rain is a verification label only,
not a predictor; unknown rainfall is not dry. Initial review requires
30 verified UTC dates and 20 distinct observed wet times, not sufficient
evidence for adoption. Only aggregate counts reach the public Actions
artifact. No dashboard, R2, live AWOS history, TAF or operational model
changes are part of this portfolio; the existing integrated candidates
and physical consistency checks remain unchanged.

## Raw-core pressure and wind uncertainty portfolio (1 December)

The 25 November `WAWP_Forecast_Confidence_Experiment_2026-11-25.zip`
(SHA-256 `7ae13bb659181c77227c377e3b1c7207e8b1a905e98e910c99414b757a001edc`)
used 150 verified archive bundles, 4,872 accepted unique cycles and a
reconciled 5,577-hour AWOS extract. Its +12–24 h, nominal 80% raw member
range versus rolling signed coverage was QFF 64.9→79.8% (Jun–Aug) and
37.3→75.4% (Nov), sustained wind 40.9→75.6% and 79.1→82.8%. Wind wet
coverage was only 50.0/53.8% on 16/13 short-lead cases. This is explored
retrospective evidence, not validated new forecast skill.

Freeze the original April–May development radii for each of the four
lead groups, with no subsequent tuning. For **the same raw seven-core
family-equal point forecast**, compare four interval constructions at
nominal 80% and 90% targets: the native min–max member range (not a
nominal probability band), fixed development absolute-error radius,
rolling 30-day absolute-error radius, and rolling 30-day signed
observed-minus-forecast residual quantiles. Reproduce the original
lower/higher empirical quantile interpolation for signed tails and
the higher absolute-error quantile. Wind bounds are nonnegative.
QFF is mean sea-level pressure, not QNH; wind is sustained speed, not gust.
The underlying raw point guidance remains unchanged. Do not use these
intervals around corrected forecasts; those require separate residuals.

Use the original +12 to +96 h six-hour grid. Fit separately by variable
and initialization-relative lead group using the strict previous 30-day
valid-time window; at least 40 distinct valid times and 15 distinct UTC
dates. Require the exact core values, current AWOS target observation
within 48 hours and training valid times strictly before initialization.
Unlike the retrospective replay's static fallback, withhold all paired
intervals when the rolling fit is ineligible; do not disguise an
inactive fit as an adaptive interval. The fixed baseline is compared
only on the same issued and verified cases. Forecast issuance is real;
remove elapsed targets and recalculate receipt lead before serialization.
Historical observation receipt latency is not proven, so do not claim
historical operational availability. Preserve original model/observation
hashes and prior records; never generate retroactive vectors.

Store the fit sample counts, dates, quantiles, current member values,
raw reference and endpoints privately in the immutable shadow forecast.
Verification compares coverage, mean width, interval score and lower/
upper miss counts on common observed targets for each variable and level.
Score by original lead band, actual receipt lead and observed six-hour
rain regime (≥1 mm wet, <1 mm dry, missing unknown). The forecast-known
rain vote, when available, is stored separately and does not affect
the fit. Report paired week-block bootstrap 95% score-reduction intervals
against the fixed reference when at least three weeks are available;
paired counts are not independent storm events. Keep the raw member
range explicitly nonprobabilistic, even when scored at the same nominal
penalty. Initial research review requires at least 30 distinct verified
UTC dates and 20 distinct wet valid times separately for each variable.
These minima and coverage are not certification or automatic promotion.
The public status contains only counts and fixed contract evidence digest.
No operational forecast, dashboard, TAF, visibility, gust or warning changes.

Reproduction gate: `PYTHONPATH=. python scripts/validate_uncertainty_replay.py
<private-original-experiment.zip>` verifies the pinned archive and compares
rolling and frozen interval endpoints on the July 5–August subset with
fully retained preceding histories. It reproduced 6,428 parameter/level
pairs (38,568 endpoints), maximum absolute difference 3.41e-13, zero
mismatches at 1e-9 tolerance. This establishes method fidelity, not new skill.

## Temperature regime attribution (1 December)

The 25 November `WAWP_Regime_Dependent_Model_Selection_Experiment_2026-11-25.zip`
(SHA-256 `42822992bddf8b34b5039f3050bbb4240032b5c4bc2822171e9cd0fdd07c4ef8`)
supported temperature day/night weighting only. Rolling joint-conditioned
Td/QFF/wind-speed blends were worse than the existing diurnal corrections
on 559 matched November integrated vectors. Hard single-model selection
was unstable, and rain-conditioned probability fits had sparse wet support.
Do not add those schemes or change the operational model mix.

The existing frozen temperature portfolio already contains day/night
weights but lacks the lead-only comparator needed to attribute any gain
specifically to local time. Add a separate versioned research extension
containing the exact eight fixed April–May primary-grid lead-only fits
from the combined temperature study (`temperature_lead_weights.json`).
The four dual-composition lead fits and eight dual day/night fits match
the earlier regime experiment exactly. Preserve the original v1 weights
and member values. On the **identical future temperature vectors**,
compare dual lead-only against dual raw, dual day/night against dual
lead-only, and the corresponding comparisons for the six-member high-
resolution composition. No re-estimation, ranking-based switching, or
selected winner. The common cohort still requires all seven feeds.

In pooled Jun–Aug, Sep–Oct and frozen November replay (4,414 cases; do
not count the alternative November refit twice), dual raw/lead/day-night
MAE was 1.161/1.092/1.048°C; the 9 km-only equivalent was
1.141/1.080/1.053°C. Thus incremental day/night skill is smaller than
the improvement against raw. The prior periods were exploratory; this
is not independent prospective proof. Existing dew-point, pressure,
wind and uncertainty research remains unchanged.

The extension references the original frozen temperature vector by
valid UTC time, and stores only the two extra predictions and same-cycle
rain-vote diagnostic. The forecast-known rain regime is zero vote = dry
signal, positive <0.5 = mixed signal, >=0.5 = wet signal; mixed means
model disagreement, not a season. It does not affect temperature weights.
Observed six-hour rain >=1 mm is a different, post-event verification
label; unknown is not dry. Score the matched seven methods by original
lead band, actual receipt lead, local day/night, forecast rain signal,
and observed wet/dry/unknown. Report paired MAE reductions and 2,500
calendar-week block-bootstrap intervals when at least three weeks exist.
At least 30 verified UTC dates and 20 distinct wet valid times are
required for initial review, not promotion. Preserve all freshness,
complete-core and full future rain-window gates; old issued vectors
are never backfilled. The public status has counts only.

Reproduction command:
`PYTHONPATH=. python scripts/validate_temperature_regime_replay.py <combined.zip> <regime.zip>`.
It verifies the original archive digests, exact 24 combined frozen fits,
12 identical dual fits in the regime study, and all seven predictions
on the three disjoint frozen holdouts. No private station rows are
added to the repository. No operational forecast, dashboard, R2 or
TAF changes.

## Successive-cycle distribution trial (1 December)

The [offline revision/CRPS study](FORECAST_REVISION_CRPS_RESEARCH.md)
found modest aggregate distribution-score gains from mixing exact
successive cycles, not reliable stability-to-accuracy relationships.
Freeze one 50/50 mixture candidate, with no new provider retrieval:
latest seven-core family-equal distribution versus the previous exact
12-hour initialization, versus the two distributions mixed equally.
Related IFS feeds retain half of one family weight within each cycle.
The mixture is not fourteen independent members. No change to live
point guidance, model weights, TAF, or warning policy.

The previous cycle must come from its original validated private shadow
source bundle, with matching digest in the training inventory, all seven
member receipts and checksums, and receipt times no later than the new
initialization. Do not substitute a retrospectively downloaded run or
a different cycle. Compare +18 to +84 hours, six-hour grid, identical
valid times and complete seven-core forecast rain windows for both
cycles, with the whole six-hour window in the future at final issuance.
Store latest/prior member values and earlier source identity only in
the immutable private forecast. Raw comparison does not require fresh
AWOS at issue; verification still requires actual target observations.

For temperature, dew point, QFF and sustained wind, independently fit
two empirical signed-residual distributions for the latest and mixed
point centers. Use matched complete historical raw cycle pairs within
the previous 30-day *valid-time* window, strictly pre-initialization
observations, at least 40 distinct valid hours/15 UTC dates, and current
target AWOS within 48 hours. Historical source bytes must have been
retrieved before actual issue; original historical receipt latency is
unknown, so these fitted residuals are a new exploratory method, not
the previous interval candidate or proof of historic real-time skill.
Equal total weight per distinct validating hour prevents duplicated
targets dominating fits. Shift each respective center by its own
observed-minus-predicted residual distribution, constrained to existing
parameter validity limits. Withhold calibration rather than falling
back or applying latest residuals to the mixed center. Fit samples and
timestamps are frozen privately; filter elapsed targets and stale fits
at final serialization. Prior forecasts remain readable, never backfill.

Compute exact weighted empirical CRPS for latest/previous/mixed and,
on the common calibration-active subset only, both new residual
distributions and raw comparators. Also report 80/90% empirical interval
coverage, width and interval score on that subset and raw-point MAE.
Rainfall uses observed complete six-hour totals and Brier score for
>=1/5 mm family votes, with descriptive .5-cut contingency counts and
CSI; no probability recalibration or warning decision. Group by lead
and actual receipt lead, observed wet/dry/unknown; use paired week-block bootstrap intervals
for score contrasts. Keep raw and calibrated sample counts distinct.
Minimum review support is 30 distinct verified UTC dates and 20 wet
valid times (separately on calibration-active cases). These are review
minima only, not promotion. The public status contains counts and
withholding reasons, not forecast or observation values.


## Exact observation matching (Phase 2)

The verification snapshot now reports a mutually exclusive reason for every
archived forecast row, and separately for each joint verification vector:
matched, future valid, elapsed but awaiting newer AWOS, before the archive
starts, missing required hourly timestamp, invalid/unavailable observation,
or no elapsed AWOS archive. Counts reconcile to the total; elapsed excludes
future forecasts. Six-hour rainfall requires all six interval-ending hourly
observations, including the five hours preceding the target. Missing rows,
calm wind direction, invalid parameters and incomplete rain windows are
never scored or imputed. A late observation may become matched on a later
replay; the immutable forecast is not changed.

The counts-only public status exposes these categories without disclosing
raw observations. Older artifacts lacking this schema remain explicitly
unavailable, not zero. Keep the 48-hour training freshness gate, frozen
candidate predictions, and review support criteria unchanged. The private
Drive `awos-inbox` is the source for this workflow; update the actual
monthly hourly export there rather than substituting the short-lived live
AWOS history or the older GitHub release inbox. Minute WGS is not used in
this verification; absent or conflicting WGS is unknown, never calm.

