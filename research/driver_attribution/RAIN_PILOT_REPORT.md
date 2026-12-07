# WAWP regional atmospheric drivers — first rainfall replay

7 December 2026 | Research branch | Outcome: hourly rain ≥1.5 mm, initialization-relative leads 12–24 h

## Decision

Keep the regional predictor research active. On the available paired 2026 archive,
recalibrating the seven-model rainfall baseline reduced Brier score by 17.3%
relative to its raw family-equal event vote. Adding archived CAPE, surface
humidity and eastward wind together increased Brier score by 2.0% relative to
the recalibrated rainfall baseline, with a slightly lower logarithmic loss.
The small sample and inconsistent scores supply insufficient evidence for an
operational environmental adjustment. The upper-air experiment remains pending
because no retrieved profile passed the source contract in this collection.

## Data and target

The replay recovered all 147 verified Single Runs bundles and five original
monthly AWOS files (August–December), plus the exact September checkpoint used
for the December 6 retrospective export. The 433 overlapping observations
passed the existing per-field reconciliation. The combined record contains
5,849 hourly timestamps. Of 4,248 planned model-cycle identities, 3,846 had
accepted payloads and zero conflicts. There are 450 eligible complete
seven-model cycles at the 00/12 UTC initializations for the selected target.

Rain refers to the one-hour accumulation ending at the UTC valid timestamp.
The observation is the WAWP airport gauge. The event threshold is the existing
research verification threshold of 1.5 mm/h. Neither Pomalaa observations nor
satellite estimates form the target. Missing observations and unavailable
model values are excluded. The baseline requires IFS 0.25° CAPE, surface RH
and wind even for its QPF-only comparison, ensuring exact common support.

## Paired model comparisons

- Raw family-equal fraction of members forecasting ≥1.5 mm. The two IFS
  resolutions share one family weight, as in the existing verification study.
- QPF baseline: the family mean and spread, wet event votes at 0.1 and
  1.5 mm/h, IFS 0.25° rain, local-hour and day-of-year harmonics and lead time.
- QPF plus surface environment: the identical baseline with IFS 0.25° CAPE,
  2 m RH and 10 m eastward wind component.
- Upper-air hybrid: the surface baseline plus K-index, PWAT, mean 700/500 hPa
  RH and eastward 925 hPa wind. The last variable is a directional proxy for
  onshore flow; a coastline-normal projection will require a documented
  shoreline orientation.

Both fitted candidates use standardized L2 logistic regression (C=0.1). Every
seven-day UTC evaluation cohort is forward-only; training outcomes end at least
one hour before the cohort's first initialization. Training must include at
least 100 paired cases, 15 distinct WITA days and ten distinct wet days.
Models use exactly the same labels in each matched comparison. The existing
evaluation start is May 15. Feature grouping and regularization are fixed for
this pilot. Previously reviewed 2026 data remain exploratory.

The source archive stores provider-cycle replay data. It does not establish
the time each cycle reached the forecaster historically. The actual issued
TITAN probability series for these 2026 dates has not been reconstructed.
The 21 recovered prospective shadow-forecast file names begin November 24,
after the last initialized cycle in this cohort (November 23). Treat the QPF
comparison as an archive-based surrogate, not a verified issued B4 forecast.

## Results

All baseline input constraints were met on 5,683 pairs across 234 WITA days,
including 50 wet pairs. The scored period was May 15 12 UTC through November 24
00 UTC. It contains 4,611 pairs, 4,261 unique valid hours, 29 wet pairs (27
unique wet hours) and 16 distinct wet days. Repeated valid hours score as
different initialization-relative cases but are retained together in
uncertainty resampling.

| Forecast | Brier score (lower is better) | Log loss (lower is better) | Mean forecast probability |
|---|---:|---:|---:|
| Raw family vote | 0.007327 | 0.062225 | 0.866% |
| Calibrated QPF | 0.006061 | 0.029429 | 0.960% |
| QPF + CAPE, surface RH and eastward wind | 0.006184 | 0.029002 | 0.889% |

Observed frequency on the scored pairs was 0.629%. Comparative BSS for the
group of environmental predictors is -0.0203 (95% interval -0.0675 to +0.0061,
seven-day block bootstrap). Fourteen-day blocks give -0.0929 to -0.0008.
Thirty-day blocks have only seven nonempty blocks and omit an interval.
These intervals describe retrospective sampling uncertainty and do not account
for feature-selection history. Log loss improves slightly, so a claim that
the predictors universally degrade the forecast is unwarranted.

| WITA period | Paired cases | Wet pairs | Observed wet days | Brier, QPF | Brier, QPF + environment |
|---|---:|---:|---:|---:|---:|
| May–June | 1,025 | 19 | 10 | 0.017435 | 0.017788 |
| July–September | 2,237 | 2 | 1 | 0.000906 | 0.000901 |
| October–November | 1,349 | 8 | 5 | 0.005966 | 0.006126 |

The July–September result reflects one wet day and provides very little
information about generalization to a normal wet season. Scores from the
combined model do not isolate the effect of any one surface predictor.
Reliability bin counts and scores for every period are in the accompanying
JSON evidence.

## Upper-air availability and acquisition

The original archive schema contains CAPE, surface humidity and surface
wind but no pressure-level profiles or column PWAT. A provider capability
probe on May 1 00 UTC returned complete IFS 0.25° pressure-level fields for
leads 12–24. The corresponding IFS 9 km response provided PWAT with null
pressure-level fields. The probe established capability for those samples,
without certifying equality to the archived source.

The matched acquisition attempted eight cycles. Five responses failed
the precipitation-identity check against the immutable archive, three
requests returned HTTP 429 and 442 planned requests were stopped. The
reason for the discrepancies remains unverified. No field values are
silently substituted from a different run, and no request was sent after
the rate-limit stop (already-started requests could finish).
Consequently zero cases passed the complete profile-data requirement.
The existing spatial numerical archive begins November 26, after this
cohort's last initialized cycle, and cannot supply additional historical
training cases. The full-service replay used baseline fallback on every
case, with no estimate of incremental profile skill.

## Next research execution

1. After the provider's applicable rate-limit reset, repeat a small
   identity-controlled IFS 0.25° sample. Confirm grid, cycle, precip interval,
   provider-run version and unit agreement, including archive request
   horizon. If the re-retrieved source differs, build a separately versioned,
   common-run replay rather than mixing surfaces and profiles of unknown
   consistency. An HTTP 429 must stop further retrieval.
2. Collect only matched profile cycles from the verified overlap, with
   source manifests, missingness, realized wet-day support and pressure
   level availability. Run the predeclared K-index, PWAT, RH and 925 hPa
   wind augmentation with the same fits and support reporting.
3. Recover the issued TITAN probability baseline and capture an immutable
   prospective comparison for at least a wet-season and dry-season
   contrast. Assess detectable BSS with the observed rare-event frequency,
   and reserve the subsequent block before considering promotion.

Primary evidence: [existing verification protocol](../../docs/RETROSPECTIVE_VERIFICATION.md),
[retrospective calibration](../../audit/retrospective_calibration/REPORT.md),
[Single Runs source specification](https://open-meteo.com/en/docs/single-runs-api),
and [aggregate pilot JSON](rain_replay_result.json).
