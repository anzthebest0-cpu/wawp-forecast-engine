# TITAN precipitation E0/E1 execution and bounded E2 decision — 2026-12-14

Research only; no production change, pilot activation, new provider or bulk archive retrieval. Reconciliation based on Astra Stage II (8 pages) and Carbon Stage II, source snapshots main 93bf6f252b7e37bc79367e28f41844e637ad9a68 and research efb34c9433506468806ac2a9f141923a52692cef.

## Actual local E0 processing

Parsed original 13-column AWOS hourly files in the project workspace using repository layout (RA column 12 / 10; UTC per existing contract, not independently established instrument metadata). No raw rows exported.

| File | SHA256 | Valid hours | Missing within observed span | >=0.1/0.5/1/1.5/5/10/20 mm | Complete 6h blocks within file | >=1mm blocks |
|---|---|---:|---:|---|---:|---:|
| 000HLY.202611.dat | c86904339fe3a0bb3489860cb6c4fc2d9fe1d0e0f29148045c688a707d1ed5ee | 720 | 0 | 27/11/10/9/5/3/1 | 119 | 8 |
| 000HLY.202612.dat | 6dc14c4f726cbeb681cbd4069ebdb2e1bca96082646251b2c654c6c6b9522f6b | 292 | 8 | 12/5/5/3/1/0/0 | 46 | 4 |

Both: zero duplicate, invalid timestamp, null and negative rain rows; minimum positive 0.1 mm. Not proof of physical gauge precision, complete December or five-year 0.5 mm frequency. Blocks UTC right-closed and end-labelled, require six observations within each file; do not append these counts to overlapping long-term snapshots.

Inspected local artifact 16653744230 (SHA256 6262cf9e656c946b344eebb50562098f74d512182ca526f6d00537bdfd9cedec): August 2026 source conflict explicitly remains. July/September/October/November parsed; Sept 718 and Oct 743 valid rain hours with 2 and 1 wet >=0.1 hours respectively; zero >=1mm/6h ends in both. November 720 hours, 27 wet >=0.1, 8 wet six-hour ends; previous artifact's 120 block count differs from strict within-file 119, reconcile boundary convention before pooling. Do not automatically backfill or declare exact archive completeness.

Inspected local artifact 16651150091 (SHA256 0843284d2ad5c21450a708723accff5d81868eaee622d9141ba0b914f0fc3186): 2925 original + 2820 recovered = 5745 records, not dashboard 5849. 147 verified bundles, 3846 accepted/4248 planned, 433 comparable rain overlaps; 3589 rejected fit groups (521+1038+1034+996), insufficient event support. This is actual aggregate inspection, not raw replay. Later NWP_OVERLAP_CANDIDATES.md reports 2159 pairs, 645 ends, 33 wet pairs, 9 wet ends, 8 wet dates; no newly reproduced synchronized cohort.

## E1 aggregate evidence independently recalculated

From audit/rainfall/replay/rainfall_replay_metrics.csv, rainfall_amount_metrics.csv, holdout_ensemble_comparison.csv. Reused Jan-Jun 2026 stitched evaluation, no issuance provenance.

| Threshold mm/h | Obs events | Median hits | Any-member hit lower–upper | All-member misses lower–upper | Union FAR lower bound |
|---:|---:|---:|---:|---:|---:|
| 0.1 | 348 | 195 | 267–348 | 0–81 | .8292 |
| 1.0 | 95 | 18 | 33–95 | 0–62 | .8499 |
| 1.5 | 79 | 5 | 21–79 | 0–58 | .8159 |
| 5 | 30 | 0 | 3–4 | 26–27 | .9091 |
| 10 | 15 | 0 | 0 | 15 | 1 |
| 20 | 3 | 0 | 0 | 3 | 1 |

Bounds from maximum single hit count and minimum of sum of member hits and total observed events; maximum single false alarms provides lower bound on union FAR. All member rows contain same observed threshold counts; 7 members 4224 rows, ARPEGE 4219, union 4224. True common mask must be checked on raw rows. All eight members have positive all-hour bias (+0.06596 to +0.19316 mm/h) and negative joint wet >=0.1 bias (-1.47570 to -0.25800 mm/h). This reversal motivates all-case QM test, not a finding of post-QM harm. Native cadence code annotations 1/3/6h are not validation of provider deaccumulation; CSV inconsistency ECMWF strict row 1h versus code annotation 3h warrants checking. No claim of causality.

## Execution contract and next gate

E1 raw common-case table: WAWP, existing load_historical_rain_pairs read-only, require unique valid keys, finite nonnegative amounts, consistent AWOS labels, common eight members. Reproduce available-member median separately. Frozen development 2023–25 and reused evaluation Jan–Jun 2026. Raw metrics by member, median, mean, upper quartile and union; count member exceedances and decompose all-case signed/absolute errors by contingency cell. Follow with past-only legacy and DB QM plus fixed-weight multiplier on/off, one-to-one onset matching and cadence audit, only when approved verified snapshot available. No fit on stitched lead. No new provider. A local standalone raw E1 runner was prepared and passed synthetic checks for mask, union, undefined FAR, error accounting, duplicate rejection; real matched SQLite absent in current local workspace, runner not yet committed or integrated. No raw historical replay has run.

E2 remains CLOSED for comparative ranking: primary provisional >=1mm/6h, 00/12 init, +8h freeze/+8h20 witness, +18..48 aligned ends; no pilot activation before separate approval. Establish latency jointly rather than shift lead to cure late receipts. Compare multi-year causal AWOS climatology (same WITA block-end, circular ±30-day calendar window, smoothed event fraction), family-equal raw vote, vote-only logistic, parsimonious ridge vote+log1p(mean). Six families; two ECMWF feeds half weight within family. Expanded feature model secondary, equal-valid-end training weight vs fixed ridge penalty development-only sensitivity; lock actual objective before prospective. Keep existing support floors as screens, not proof of power; fit fallback raw vote and separate coverage. Proposed practical point margins 5% vs raw and 2% vs climatology pending station utility and predeclared power design; paired 14-day WITA block uncertainty, 7/28 sensitivity. No effect-size guarantee; CI crossing zero inconclusive. Protect full annual evaluation with blinded support-only extension. Separate existing local next-hour pressure and temperature projects; no new engineering expansion.

Next: obtain authorized local verified historical SQLite snapshot and exact-cycle bundles once, not automatic Drive retries; run raw E1 then QM/timing on same mask. Reconcile August conflict and native intervals first. Linux resource estimates are not measured; no migration or new live service.
