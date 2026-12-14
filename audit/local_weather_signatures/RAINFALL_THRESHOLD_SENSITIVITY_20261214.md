# Rainfall threshold sensitivity — aggregate evidence, 14 December 2026

Research only. Recomputed from pinned repository aggregates at cd4f77c08535c7f1b0174ff78d91a53010ededfc. No archive download, new provider requests, raw row access, model fitting, or production changes.

Sources:
- audit/current_release/rainfall/rainfall_audit_summary.json
- audit/rainfall/replay/metric_denominator_comparison.csv
- audit/rainfall/replay/holdout_ensemble_comparison.csv

## Observation support
19 July 2021–31 July 2026 UTC: 44132 expected hours; 43193 stored; 939 missing; 1075 null rain; 42118 valid rainfall hours (95.44% of expected). Counts are nested thresholds, not independent storm counts. Maximum recorded hourly amount 86.9 mm (historical audit; gauge QC not independently repeated).

| Threshold mm/h | AWOS wet hours | Valid-hour % | Development wet hours/episodes | Replay holdout wet hours/episodes | All8 holdout POD/FAR/CSI |
|---:|---:|---:|---:|---:|---|
| 0.1 | 3763 | 8.93 | 2194/1115 | 348/173 | 0.5603/0.8138/0.1625 |
| 1.0 | 1462 | 3.47 | 853/523 | 95/67 | 0.1895/0.8218/0.1011 |
| 1.5 | 1233 | 2.93 | 716/458 | 79/56 | 0.0633/0.8438/0.0472 |
| 5.0 | 596 | 1.42 | 343/277 | 30/26 | 0.0/undefined/0.0 |
| 10.0 | 247 | 0.59 | 143/117 | 15/14 | 0.0/undefined/0.0 |
| 20.0 | 76 | 0.18 | 43/40 | 3/3 | 0.0/undefined/0.0 |


At 0.1 vs 1.5 mm/h positive support is 3.05x; 1.0 vs 1.5 is 1.19x. For the full archive at 1.5 there are 805 contiguous wet episodes; episodes not necessarily independent storms. Monthly UTC aggregates at 1.5: May–Oct 530/20803 valid hours (2.55%), Nov–Apr 703/21315 (3.30%); boundary months partial, no regime-adjusted inference. Month-wise episodes cannot establish storm independence.

## Interpretation
Continuous historical stream replay 2023–25 development and Jan–Jun 2026 reused holdout: 25729 and 4224 common valid hours. No initialization/lead or actual receipt provenance; not independent future skill today. At >=5 mm/h both fixed all-eight median and development-selected top-three median have zero hits on 30 events; at >=10 and >=20 neither issues any positive forecast. Undefined FAR when no forecast positives, not zero. At 1.5 mm/h paired 7-day CSI gain CI -0.00849 to 0.05825 (prior replay). Different event prevalence prevents ranking thresholds by raw CSI alone. Lower occurrence threshold is not an improvement in forecasting heavy rain.

## Next bounded raw-data analysis (pending)
Predefine 0.1, 0.5, 1, 1.5, 5, 10, 20 mm per complete preceding hour; 0.1 subject to gauge resolution, 0.5 retained primary local next-hour exploratory target, 1.5 legacy comparator. Separate meteorological magnitude from aviation impacts. Do not change targets based on retrospective performance. On one authorized local read-only archive, validate interval/time/QC/source and sensor regimes, report valid hours, distinct wet dates, contiguous episodes with missing hours breaking runs, WITA hour/season support and gap sensitivity. Match exact-cycle seven-member forecast common cases per lead band; report both pair and unique-hour/date/episode counts, availability, Brier/reliability/AP, POD/FAR/CSI and paired 7/14/28-day block uncertainty subject to support; compare fixed baseline and frozen candidates, no scoring-driven threshold choice. Do not merge continuous forecast stream with exact-cycle data. No 0.5 count, cross-threshold wet dates, full diurnal or exact-cycle threshold counts can be inferred from available aggregate files. Recent bulk retrieval failed due to rate limiting; do not repeat automatically. No calibration promotion.
