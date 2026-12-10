# Phase 4C — multi-year archive recovery and representativeness
10 December 2026. Research only, no operational promotion.

## Recovery and provenance
Restored the existing private Drive checkpoints/wawp_forecasts-45206519366-1.db.zst to a disposable local file, SHA-256 96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa matches src/retrospective_observations.py. SQLite quick_check returned ok. Read only station Bandara_Sangia_Ni_Bandera from awos_observations, 43,626 rows 2021-07-19 04 UTC through 2026-08-19 00 UTC. The awos_observations_1min table is empty. Original August–December hourly DAT files contain 3,029 unique timestamps. The overlap is 433 timestamps, all comparable values agree (T 429, Td 432, RH 432, pressure 433, rain 433, speed 432, direction 432). Keep the checkpoint before 1 Aug 2026 and original DAT thereafter; never fill gaps within original-file period with a secondary source. Older normalized hourly data before July 2026 lack original raw file manifests in this checkpoint; the historical interval/unit and legacy parser assumptions require source confirmation for meteorological promotion. Do not treat checkpoint gust zeros as evidence of no gust. The September baseline ZIP central directory contains only the compressed DB and manifest; no separately packaged raw observations. Its DB was not restored in this phase.

Existing GitHub release awos-inbox (release id 363578240) lists 51 original daily minute DAT files from 30 Jun–19 Aug 2026 and two monthly hourly DAT files July and August. The checkpoint ingest manifest independently identifies 51 minute assets covering this period, but does not retain raw rows. Recent private Drive inbox contains 97 daily DAT files 19 Aug–23 Nov. Combined inventory = 147 unique daily filenames from 30 Jun–23 Nov inclusive (one overlapping date). The 50 additional dates have NOT been downloaded or independently checked in this phase; compare overlapping 19 Aug file hashes before consolidation. No verified pre-30-June minute raw archive located; do not infer absence from a limited search. Candidate additional station sources: older original AWOS station exports and independent WAWP METAR/SPECI logs / TAF verification spreadsheets (not yet inspected for label completeness).

## Hourly QC and coverage
46,222 unique timestamps of 47,171 expected (97.99%), 949 missing timestamps. 45,147 valid rain values (95.71% of expected hours). Valid T 44,903; Td 44,959; RH 44,952; QFF/pressure 45,142; WS 45,098; WD 45,096. No out-of-range observations under broad QC (T -50..65, Td -80..65, RH 0..100, pressure 800..1100, rainfall 0..500, WS 0..150, WD 0..360); no Td>T. This is not instrument calibration or provenance validation.

| UTC year | Expected hours | Valid hourly rain | Rain >=1.5 mm hours | Wet WITA dates within UTC-year subset | Qualifying onsets |
|---|---:|---:|---:|---:|---:|
| 2021 (partial) |3980|3868|128|69|51|
| 2022 |8760|7554|308|149|110|
| 2023 |8760|8610|187|103|83|
| 2024 |8784|8717|304|154|123|
| 2025 |8760|8402|225|115|83|
| 2026 (partial) |8127|7996|90|57|44|

Overall 3795 hourly rain >=0.1 mm; 1242 >=1.5 mm. Onset definition unchanged: wet interval >=1.5 mm preceded by 3 exact observed hourly zeros, reindex to exact UTC hours, no missing filled. 494 qualifying onsets on 458 WITA dates. They are not thunderstorm labels and not fully independent; only 4 qualifying onsets previously assessed at minute-resolution in recent 97-day cohort. No minute-scale inference from hourly data. 2022 has substantially lower rain coverage; incomplete years must not be compared using unadjusted totals as climatological normal.

## Multi-year descriptive wind climatology
Same phase 4B dry-day and sector definition: 24 interval-ending rain values all zero (midnight rain assigned to preceding WITA date), 24 valid hourly WS and WD on WITA day, west 225–315 degrees at >=2 kt, east 45–135 degrees at >=2 kt, no direction average. 726 eligible WITA days; 527 in 2021–25 and 199 in 2026. Dates and months are unequally represented; do not regard pooled frequencies as climatological probabilities for every month. Retrospective all-day dry selection uses future rain and cannot be an operational predictor.

| WITA | West frequency % | East frequency % | Mean wind kt |
|---|---:|---:|---:|
| 00 |11.7|34.8|2.37|
| 03 |13.6|31.0|2.40|
| 06 |13.5|34.2|2.42|
| 08 |16.5|40.9|2.98|
| 09 |39.8|31.7|3.89|
| 10 |59.2|22.5|4.65|
| 12 |78.2|13.4|5.37|
| 13 |83.2|9.8|5.71|
| 14 |84.2|6.5|5.66|
| 16 |65.8|9.8|4.67|
| 18 |19.0|23.6|3.06|
| 20 |8.0|51.0|2.64|
| 21 |8.1|54.1|2.56|

| Month | Dry days | West frequency at 06 WITA % | West frequency at 13 WITA % |
|---|---:|---:|---:|
| Jan |58|46.6|94.8|
| Feb |52|46.2|92.3|
| Mar |47|31.9|91.5|
| Apr |41|7.3|90.2|
| May |20|0.0|70.0|
| Jun |44|0.0|52.3|
| Jul |68|0.0|64.7|
| Aug |100|0.0|62.0|
| Sep |94|0.0|84.0|
| Oct |92|1.1|98.9|
| Nov |58|12.1|96.6|
| Dec |52|40.4|100.0|

Cross-year comparison (not independent held-out forecast validation): west-sector frequency in 03–06 vs 12–16 WITA = 14.75% vs 75.56% in 527 dry days of 2021–25; 12.06% vs 83.02% in 199 dry days of 2026. Mean 12–16 wind speed 4.90 vs 6.49 kt. Supports recurrent daytime westerly pattern, not universal sea-breeze onset or physical attribution. Wet season predawn west sector is often present, so a single fixed reversal criterion is inappropriate. Further distinguish synoptic regimes, wind reference, coastal orientation, local terrain and rain effects.

## Next gate
1. Audit 50 additional minute dates from release, resolve overlap, search station archive for earlier raw dates (prioritize Dec–Apr), preserve hashes and original units. Do not create a new permanent storage service.
2. Validate older hourly source semantics, missingness by hour/month, regime and instrument changes. Fit monthly/time-of-day conditional baselines on earlier years, hold out later years; avoid retrospective future dry-day eligibility in predictive test.
3. Use hourly rain onset target and preceding hourly features for separate long-range exploratory study; compare monthly/local-hour climatology and persistence with chronological block splits. Minute precursor model is a separate sample-limited study; never apply hourly thresholds to minute features.
4. Retrieve independently dated WAWP thunderstorm labels and assess reporting coverage before TSRA or convective-outflow classification. No operational thresholds, TAF changes, or dashboard detector until independent validation.

No raw data uploaded to GitHub. This report is aggregate-only and records actual source recovery and exploratory climatology, not a validated operational model.
