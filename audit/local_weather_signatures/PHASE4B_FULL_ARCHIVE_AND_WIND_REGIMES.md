# Phase 4B — full minute archive QC and exploratory local wind regimes
10 December 2026. Research only. No change to production forecast or TAF, live data collection, retention, or operational thresholds. All 97 original daily DAT files and five monthly DAT files in the existing private awos-inbox were read in a temporary workspace. The additional ZIP was not required because every daily file was available. No raw station rows or per-event timestamps are included here.

## Full minute archive QC
Period 19 August–23 November 2026 UTC, inclusive; WAWP station identifier 000. Verify file date and timestamp, preserve existing parser scales (temperature, dewpoint, QNH and rainfall /10). Compare all original tokens for duplicate timestamps; quarantine the entire conflicting timestamp instead of arbitrarily retaining one record. No interpolation. Physical range screens: WS 0–150 kt, WD/WGD 0–360°, WGS 0–200 kt, T −50–65°C, Td −80–65°C, RH 0–100%, QNH 850–1100 hPa, rain 0–500 mm, solar 0–1600 W/m²; no screened violations or Td>T in cleaned minute sample. These are broad QC bounds, not instrument calibration validation.

| Metric | Count |
|---|---:|
| Expected minute timestamps | 139680 |
| Raw minute rows | 139489 |
| Missing timestamps | 197 |
| Extra duplicate rows | 6 |
| Conflicting timestamps quarantined | 6 |
| Clean unique timestamps | 139477 |
| Invalid or wrong-date timestamps | 0 |
| Days with missing or duplicate timestamps | 13 |
| Valid wind speed / direction | 139420 each |
| Valid temperature | 139394 |
| Valid dewpoint | 139408 |
| Valid humidity | 139420 |
| Valid QNH | 139425 |
| Valid rain snapshot | 139437 |
| Valid solar radiation | 139394 |
| Populated WGS | 119, all positive, on 10 days |

The largest gap was 109 minutes in one daily file. The gust field is populated in only 0.0853% of clean rows. This may reflect reporting semantics or missing measurements; absence is not verified absence of gust. No gust-front validation from this field alone. No raw data uploaded to GitHub.

The five hourly files span 1 Aug–5 Dec 14 UTC, with 3029 of 3039 hourly rain values and nine wet hours >=1.5 mm/h. Exact overlapping hour boundaries: 2324 of 2324 rolling minute rain values agree with interval-ending hourly RA36, eight of them >=1.5 mm. Never sum the minute rolling accumulation. QNH in archived minute files is not assumed equivalent to live altimeter field or hourly QFF.

## Endpoint support
At all 2328 hourly issue times inside minute archive, exact endpoints (not live ±2 min tolerance) yield valid 30-minute temperature 2317, 60-minute QNH 2320, 15-minute sustained wind 2320, 15-minute circular source bearing 2178 (non-calm endpoints only), 30-minute RH 2319, 30-minute T−Td 2317. All six valid jointly on 2171 issue times. Exact continuous 61-minute timestamp coverage on 2309 issue times; this is not complete variable coverage.

## Rain onset exploratory comparison
Target next hourly interval >=1.5 mm after three fully observed zero-rain hourly intervals ending at or before issue. Only exact trailing feature endpoints at/before issue. Within minute archive: 2261 eligible hourly issues with known next-hour rain; 4 positives on four UTC/local dates, 2247 zero-rain controls, 10 light-rain targets excluded. All four positives have six valid tendencies. A fifth qualifying positive in the five hourly files lies outside minute coverage. No fit or threshold optimization. All four cases in November at 15–17 WITA. Compare with complete-feature dry controls in November at those three local hours, excluding all four positive local dates: 40 control hours across 17 days. This is exploratory matching, not independent verification.
| Descriptive condition | Wet | Dry controls |
|---|---:|---:|
| QNH rise >0 | 4/4 | 13/40 |
| Cooling <0 | 3/4 | 29/40 |
| Cooling AND QNH rise | 3/4 | 13/40 |
| Sustained wind decrease | 4/4 | 14/40 |
Median QNH change +0.45 hPa wet vs −0.20 hPa dry; median T change −0.70°C wet vs −0.30°C dry. Dry controls are intentionally matched, not population prevalence. No claim of POD, FAR, accuracy, calibrated probability, or independent skill. Four event days are insufficient; cooling alone is common even without rain. Gust-front/TSRA requires independent event labels and a suitable gust/radar/remote archive.

## Wind regime climatology (exploratory)
Select 82 WITA dates (20 Aug–23 Nov) with all 24 ending-hour rain measurements zero and all 24 hourly wind measurements valid, using 10-min hourly WD/WS. Assign interval-ending rain at midnight to preceding WITA day (subtract one second before grouping). West sector 225–315°, east sector 45–135°, speed >=2 kt; calm is non-sector. These sectors are descriptive, not independently verified onshore/offshore definitions. Vector wind components are meteorological from-direction u=−speed*sin(WD), v=−speed*cos(WD); no linear averaging of angles.
| WITA hour | West-sector frequency | Mean wind kt |
|---|---:|---:|
| 06 | 0.0% | 2.44 |
| 08 | 6.1% | 3.15 |
| 09 | 46.3% | 4.88 |
| 10 | 68.3% | 6.11 |
| 11 | 86.6% | 6.77 |
| 12 | 95.1% | 7.78 |
| 13 | 97.6% | 8.12 |
| 14 | 93.9% | 7.87 |
| 16 | 82.9% | 6.07 |
| 17 | 53.7% | 4.89 |
| 18 | 22.0% | 3.84 |
| 19 | 6.1% | 3.13 |
| 20 | 0.0% | 2.83 |
Paired dry dates: west-sector frequency 0% at 03–06 and 90.49% at 12–16; 81/82 days have larger afternoon than predawn frequency. Mean hourly speed 2.23 vs 7.43 kt. East-sector frequency 81.7% at 20 WITA.

### Minute-resolution descriptive detection pilot
Use the same 82 complete hourly dry dates. Reindex cleaned minutes to exact minute grid. Valid wind requires observed speed and observed direction unless calm; calm is non-sector. A trailing 30-minute window qualifies if >=27 valid minutes and >=21 sector minutes. Morning eligibility: 03:00–05:59 has >=162 valid minutes and <=18 west-sector minutes. First qualifying west window ending between 06:00 and 13:00 WITA: 79/82 eligible dates. Median detection 09:22 WITA; 10th–90th percentile 08:28–11:04. Evening eligibility: 12:00–15:59 has >=216 valid minutes and >=168 west-sector minutes. First qualifying east window ending 16:00–23:59: 72/74 eligible dates (eight afternoon-ineligible, two eligible but no detection). Median detection about 18:55; 10th–90th percentile 18:05–20:29. These are retrospective detection endpoints, not forecast lead times or physical onset labels. Window selection and sectors are exploratory; full-day dry selection uses later observations and MUST NOT be used as a real-time predictor.
| Month | Dry dates | West detected / eligible | Median WITA | East detected / eligible | Median WITA |
|---|---:|---:|---|---:|---|
| Aug | 12 | 9/12 | 10:59 | 11/11 | 18:22 |
| Sep | 27 | 27/27 | 09:34 | 26/26 | 18:39 |
| Oct | 28 | 28/28 | 09:11 | 23/25 | 19:22 |
| Nov | 15 | 15/15 | 09:07 | 12/12 | 19:10 |

## Decision / phase 4C gate
Wind regime timing is the strongest immediate research lead: establish source direction reference and local coastal/terrain orientation, obtain independent rainy-season samples, then compare prospective onset timing against local-hour climatology and persistence without a future dry-day filter. Use separate chronological fit/test days, event-based timing errors and abstentions, and day-block uncertainty. For rain, recover longer WAWP hourly/minute archives and independent METAR/SPECI or thunder reports; existing Pomalaa station events are not substitutes. Keep all weather classification outside production until independently validated. No extra permanent storage required for these analyses.
