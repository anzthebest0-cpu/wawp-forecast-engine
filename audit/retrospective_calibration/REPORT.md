# WAWP rolling-origin diurnal calibration and rainfall verification

6 December 2026. Research only.

## Observation recovery and pairing

The read-only recovery uses the exact September checkpoint preserved during
[storage cutover](https://github.com/anzthebest0-cpu/wawp-forecast-engine/pull/4).
The downloaded compressed checkpoint matched the documented SHA-256 and SQLite
quick-check returned OK. It supplied 2,820 April–July hourly rows. The
August–December original text exports supplied another 3,029 rows. The
433 overlapping checkpoint timestamps agree with the original files in every
comparable field (429 temperature, 432 dewpoint, 433 pressure, 432 wind speed,
432 wind direction and 433 precipitation values).

| Earlier month (UTC) | Recovered hours | Valid rain hours | Hours ≥1.5 mm |
|---|---:|---:|---:|
| April | 697 | 689 | 7 |
| May | 674 | 672 | 26 |
| June | 705 | 705 | 8 |
| July | 744 | 743 | 2 |

The rainfall counts exactly match the [August 2 current-release audit](../current_release/rainfall/rainfall_audit_summary.json).
July ingestion has an original hourly asset manifest. April–June original
text files were absent from the accessed inbox, and their normalized
database records must retain that source qualification. Raw text observations
take precedence. Gaps in their date range are not backfilled from the checkpoint.

The expanded analysis verifies 147 checksummed forecast bundles, 4,248
planned model-cycle identities, 3,846 accepted identities and zero conflicting
source hashes. Common forecast validity covers 2 April–27 November UTC. The
observation archive extends through 5 December UTC. No new forecast data were
requested from providers.

## Experiment contract

Use exact 00/12 UTC initializations, valid WITA hours, and 12–24, 25–48,
49–72, and 73–96-hour initialization-relative lead bands. Compare seven
complete core model feeds and a family-equal mean with half-weight on each IFS
resolution. Each candidate is fitted separately by lead band and parameter.
Training uses only forecasts initialized before the test initialization and
observed valid hours ending at least one hour before it. A fit requires 100
pairs and 15 distinct WITA days. A local-hour fit requires 10 distinct WITA days.

Fixed candidates: untouched raw, trailing 30-day all-hour mean bias,
30-day day/night bias, 30-day local-hour bias, 30-day shrunk local-hour bias,
60-day shrunk local-hour bias, season-conditioned shrunk local-hour bias
with past-only support, and trailing 30-day empirical quantile mapping.
Every candidate scores the same future cases. Shrinkage uses
distinct-day support divided by support plus 15. All-hour fallback is
counted, and the tested full sample had no local-hour fallback.

Verification starts at the 15 May UTC initialization and ends at the last
matched November valid hour. Every evaluation date was unseen by its
particular fit; the archive was previously studied, so this is an exploratory
rolling-origin replay, without a pristine final holdout. Archive retrieval
time cannot establish historical dissemination time. Use the existing
prospective immutable capture for independent promotion evidence.

## Results

Family-equal ensemble across all lead bands, 195 represented WITA days:

| Variable | Raw MAE | 30-day hourly corrected MAE | Relative improvement | Paired MAE delta 95% weekly-block interval |
|---|---:|---:|---:|---|
| Temperature (°C) | 1.374 | 0.813 | 40.8% | −0.684 to −0.452 |
| Dewpoint (°C) | 1.128 | 0.877 | 22.3% | −0.369 to −0.106 |
| MSL pressure (hPa) | 0.384 | 0.290 | 24.5% | −0.122 to −0.068 |
| Wind speed (kt) | 2.271 | 1.321 | 41.8% | −1.170 to −0.713 |

All seven individual temperature models improve under this candidate.
ECMWF 0.25° changes from 2.693°C to 0.900°C MAE. The family-equal
temperature candidate has 30,307 common initialization/valid-hour pairs
but only 4,583 unique valid hours. Repeated cycles are dependent. The
exploratory intervals resample whole WITA calendar weeks.

| Temperature family-equal test period | Raw MAE (°C) | Hour30 MAE (°C) |
|---|---:|---:|
| May–June | 1.243 | 0.844 |
| July–September | 1.542 | 0.828 |
| October–November | 1.190 | 0.767 |

Local-hour correction is also the lowest pooled ensemble MAE of the eight
methods for all four tested parameters. That is a retrospective selection,
and its rank does not constitute an independent prospective result.

### Wet-weather and joint-state limitations

Observed one-hour precipitation ≥1.5 mm is used only to stratify verification,
never to select corrections at forecast time. On 191 paired cases across 17
wet days in the rolling-origin evaluation, temperature MAE changes from
2.266 to 2.173°C, dewpoint from 1.143 to 1.006°C, wind from 2.129 to 2.055 kt,
and pressure from 0.532 to 0.682 hPa. All wet-subset paired intervals include
zero, and pressure accuracy deteriorates numerically.

Separate hour-conditioned temperature and dewpoint corrections also produce
dewpoint above temperature in 1,111 of 30,307 matched ensemble cases (3.67%).
Raw family-equal vectors had zero such violations. Capping corrected dewpoint
at corrected temperature retained the improvement on those same 30,307
cases (raw Td MAE 1.127°C, independent correction 0.877°C, cap 0.879°C).
The capped wet-subset MAE is 1.007°C. This is a physically consistent
candidate for independent evaluation. Do not apply independent scalar
correction to the operational state.

### Rainfall event evidence

The expanded 12–24-hour common cohort has 5,773 pairs, 234 represented days,
48 unique observed wet valid hours, and 33 distinct wet WITA days at the
1.5 mm/h threshold. This meets the dashboard's descriptive 10-wet-day
minimum, compared with five wet days in the earlier snapshot. Repeated
forecast-cycle pairs are not independent storms.

| 12–24-hour model | POD | FAR | CSI |
|---|---:|---:|---:|
| GFS | 0.220 | 0.912 | 0.067 |
| IFS 9 km | 0.140 | 0.897 | 0.063 |
| CMA | 0.260 | 0.935 | 0.055 |
| Family-equal | 0.040 | 0.941 | 0.024 |

Complete UTC-aligned accumulation windows within the same initialization
and lead band give the following 12–24-hour results:

| Product | Threshold | Common pairs | Wet days | GFS POD | GFS FAR | GFS CSI |
|---|---|---:|---:|---:|---:|---:|
| Hourly | 1.5 mm/h | 5,773 | 33 | 0.220 | 0.912 | 0.067 |
| Three-hour | 1.5 mm/3h | 1,766 | 37 | 0.538 | 0.763 | 0.197 |
| Six-hour | 1 mm/6h | 876 | 37 | 0.771 | 0.678 | 0.294 |

The thresholds and accumulation windows define different events. Their
scores cannot be interpreted as a direct gain on the same heavy-rain target.
Nonetheless the complete-window results establish a useful separate
benchmark for broader rain potential. False alarms remain substantial.
None of these strict precipitation results supports operational event-based
weighting. Local onset, strong-wind impacts and issued TAF verification
require separate validation.

## Reproduction

```sh
PYTHONPATH=. python -m src.retrospective_calibration \
  --historical /path/to/verified-single-runs \
  --obs /path/to/original-hourly-awos \
  --checkpoint /path/to/wawp_forecasts-45206519366-1.db.zst \
  --out audit/retrospective_calibration/results.json
```

The compressed aggregate result contains per-model, lead-band, local
day/night, wet-event and period-specific scores. Raw station observations
and individual forecast records remain private.
