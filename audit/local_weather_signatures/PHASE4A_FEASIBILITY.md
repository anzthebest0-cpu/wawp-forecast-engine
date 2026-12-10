# WAWP local weather signature research — Phase 4A feasibility gate
10 December 2026. Research only; no operational detector, calibration, warning, TAF, storage change or new data collector.

## Actual private archive inventory
Read-only Google Drive awos-inbox listing returned 103 entries: 97 daily minute DAT files, one ZIP (not opened or counted as an additional day), five hourly DAT files. Daily filenames form an uninterrupted 19 August–23 November 2026 sequence; date labels do not establish complete observations. Hourly months August–December 2026. The 24-hour rolling AWOSnet service is a separate source, not the historical archive. Additional earlier archives have not been audited in this phase.

## Direct observation content audit
All five original hourly files and a purposive 12-day minute sample were fetched and parsed locally. Minute sample covers early/late dates, undersized/oversized files, and five dates with hourly rainfall >=1.5 mm. No raw station rows are committed. Use existing parser semantics: hourly first (10-min) WD/WS pair and final RA36 divided by ten; hourly rainfall interval ending. Minute QNH, not QFF or necessarily the same quantity as live AWOSnet altimeter; minute rain rolling one-hour snapshot (never summed). Dates interpreted UTC according to existing archive contract.

| Quantity | Result |
|---|---:|
| Hourly period | 1 Aug 00 UTC – 5 Dec 14 UTC |
| Expected / observed unique hours | 3,039 / 3,029 |
| Missing hours | 10 |
| Rainfall >=0.1 mm/h | 32 hours |
| Rainfall >=1.5 mm/h | 9 hours on 6 UTC dates |
| Max hourly rain | 20.3 mm |
| Minute files inspected | 12 of 97 |
| Expected minute timestamps | 17,280 |
| Raw minute records | 17,123 |
| Missing minute timestamps | 163 |
| Extra duplicate rows | 6 |
| Conflicting duplicate timestamps quarantined | 6 |
| Unique minute rows after quarantine | 17,111 |
| Populated minute gust values | 71 |
| Exact minute/hour rainfall boundary pairs | 286 |
| Boundary rainfall agreement | 286/286 |
| Matched wet boundaries >=1.5 mm | 8 |

The two duplicate-bearing files include distinct measurements at repeated timestamps; do not choose the first/last row arbitrarily. The sample deliberately targets known problematic and wet files, so the observed defect/gust rates must not be extrapolated to all 97 days. The 31 October WAWP file in this sample was dry, despite the prior Pomalaa rainfall case; preserve station identity and do not substitute that event as WAWP ground truth.

## Initial onset feasibility
For an exploratory target, define a wet hourly interval ending at h (>=1.5 mm) following three fully observed dry hours (exactly zero). Predict only from observations at or before h-1h, i.e. the START of the target interval, not at its wet end. Exact 15/30/60-minute endpoints are required for this archive pilot; do not impute or use later observations. In the five hourly files this rule yields five eligible event hours; four have the sampled minute endpoints (the fifth is outside the minute archive's date coverage). Three of four show cooling, all four show QNH rises, and none show an increase in sustained wind in the preceding 15 minutes. These tiny selected samples do not establish skill, thresholds, a gust front, or thunderstorm labels. A wet event not preceded by three dry hours is excluded from this particular onset target, not assumed absent.

## Next gates
1. Run a full private minute archive QC (all 97 days, including date/UTC alignment, missing timestamps, conflicting duplicates, variable-wise validity, gust coverage, exact endpoint availability). Inventory any longer station-specific archive and METAR/SPECI or thunder logs.
2. Construct minute predictor time series at fixed issue times with trailing 15/30/60-minute endpoint tendencies, circular wind changes only for non-calm endpoints; consider robust trailing trends as distinct candidates. Keep archived QNH and live altimeter definitions separate until reconciled. Never sum rolling minute rain. Separate endpoint availability from continuous-window coverage.
3. Use hourly RA36 labels for rain onset/persistence; use matched dry control windows from same local hour and season, explicitly exclude uncertain/gappy labels. For convective outflow or TSRA, require independent thunderstorm/aviation report or suitable remote-sensing labels; hourly rain alone cannot identify these phenomena. For breeze regime work, require local wind reference, terrain/coast orientation and non-rain conditions; no automatic runway direction.
4. Predeclare candidates, use chronological splits by independent event/day, held-out wet-season cases, same-hour climatology/persistence baselines. Evaluate event-based POD, FAR, CSI, lead time, and confidence intervals with day/event blocks; no minute-row pseudo-replication. With only six wet dates in the retrieved hourly period, no operational detection promotion is supported. Obtain a longer wet-season WAWP archive before fitting and validating robust thresholds.
5. Only after independent validation consider showing experimental evidence in the existing Evolution dialog. Do not alter current forecast/TAF decisions.

This is a completed initial inventory and sample-level data audit, not a full-archive validation or a prediction model. No new data acquisition service, archive, or permanent operational storage is needed for the initial work.
