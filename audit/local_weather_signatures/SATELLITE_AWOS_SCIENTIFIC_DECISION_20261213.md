# Satellite–AWOS exploratory verification: scientific decision, 13 Dec 2026
Research only; no operational promotion. Run 49100290297, head fbfd069d4d8f02329d009f92ab6e1d10c445265e, completed success 10:49:57 UTC. Artifact 16670850095, ZIP SHA256 c3a4572ae26f29b7906c1224b1b72995fb35bc3e39050bf277b5d4d2fd4d50f7 verified locally against job log. Recalculated all 72 contingency tables' denominators, event totals, POD, FAR, CSI and frequency bias from counts and reconciled all reported paired CSI point contrasts. Bootstrap intervals read from artifact, not independently reconstructed without raw paired rows. These verified numbers supersede preliminary chat figures.

## Coverage
Checkpoint source: 43,626 historical station rows, 42,551 valid rainfall, 1,075 invalid/missing. Normalized checkpoint rather than original raw records; measurement era, clock and rainfall conventions provisional. IMERG long cohort 20 July 2021–30 Sep 2025 WITA: 35,011/36,816 hourly, 11,570/12,272 three-hour, 1,347/1,534 daily complete windows. Common paired cohort 2 Jan 2024–31 Aug 2025 WITA: 14,067/14,592 hourly, 4,660/4,864 three-hour, 552/608 daily. GSMaP available on 600 of 608 days; cached negative-to-zero handling unresolved. Missing gauge data not dry. Primary event thresholds .5 mm/hour, 1.5 mm/3h, 5 mm/day. Different thresholds and complete-case cohorts: do not attribute all scale differences solely to aggregation.

## Common paired cohort
| Product | Hourly CSI | 3h CSI | Daily CSI | Daily MAE mm | Daily amount ratio |
|---|---:|---:|---:|---:|---:|
| IMERG nearest | .20108 | .24246 | .42007 | 6.26975 | 1.12229 |
| IMERG 25km mean | .21538 | .26515 | .43233 | 5.63769 | 1.01793 |
| GSMaP nearest | .18832 | .23647 | .43116 | 5.89400 | 1.06725 |
| GSMaP 25km mean | .20000 | .24005 | .45594 | 5.57916 | .98712 |

Nominal 95% paired 7-day calendar-block intervals, 5000 replicates, 87 populated blocks in common cohort:
- IMERG area minus nearest CSI: hourly +.01430 [.00438,.02491]; 3h +.02269 [.00882,.03706]; daily +.01226 [-.02342,.04841].
- GSMaP area minus nearest: hourly +.01168 [.00507,.01826]; 3h +.00358 [-.00705,.01421]; daily +.02478 [.00861,.04145].
- IMERG area minus GSMaP area: hourly +.01538 [-.00351,.03410]; 3h +.02510 [.0000224,.05021] barely excludes zero nominally, multiple comparisons and alternative block lengths not assessed; daily -.02361 [-.06131,.01714]. No robust universal product winner.
- Long IMERG area minus nearest: hourly +.01460 [.00724,.02209], 3h +.02890 [.01757,.04019], daily +.01218 [-.01388,.03986].

Heavy rain limitation: common cohort 212 observed >=5 mm hourly events, IMERG nearest 18/212, IMERG area 14/212, GSMaP area 13/212. Long IMERG cohort 539 events, nearest hits 45, area 28. Area averaging reduces some false alarms and MAE but smooths point extremes. Near-zero total amount bias does not establish event accuracy. Common hourly primary FAR .755–.787; daily .444–.480. Common daily 166 observed >=5 mm events, GSMaP area detects 119, misses 47 and has 95 false alarms. No baseline-relative forecasting skill assessed; these are retrospective retrieval agreement statistics, not forecasts.

## Decision
Sufficient evidence for preliminary usage boundary: AWOS remains reference for point rainfall verification and local nowcast labels; satellite daily/3h regional context is promising but not operationally validated; neither product for replacing AWOS, estimating exact hourly onset or issuing point heavy-rain warnings. No universal product preference, no operational threshold or weights changed. Pause further satellite retrieval and ERA5/coastal mechanism experiments. Preserve aggregate artifact and this decision; original overlapping AWOS exports and gauge-independence/quality flags needed before publication or stronger validation. No more retrospective sweeps just to improve scores. Next priorities: A measurement crosswalk and corrected local pressure candidate prerequisites; B current original December export, GFS source and independent custody/readiness. If no new source evidence, stop rather than generate additional experiments. No live activation or production changes.
