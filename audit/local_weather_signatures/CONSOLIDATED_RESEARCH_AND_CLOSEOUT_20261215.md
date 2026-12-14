# TITAN consolidated decisions and parallel closeout — 15 December 2026

Status: research draft; not an operational promotion, institutional authorization, signed freeze or pilot activation. Supersedes older *pending execution* statements for stitched E1 only; preserves original reports. Research evidence through head a9f328da646cfea364662aaeaa076e1bb5dade53; operational main checked 93bf6f252b7e37bc79367e28f41844e637ad9a68. User reviewed consolidated findings and approved parallel continuation.

## Evidence-based candidate register

| Research | Measured historical finding | Proposed decision |
|---|---|---|
| AWOS hourly archive | 42,118/44,132 valid hours July 2021–July 2026; 3,763 >=0.1mm, 1,233 >=1.5mm, 76 >=20mm | Ground reference; metadata and original-vs-normalized lineage remain open |
| Local pressure | Lag3 direct next-hour >=0.5mm, 2056 windows/87 positives/42 dates; BS .03318516 to .03236602; gain 2.468%, 7d CI crosses zero | Retain state vs pressure as separate local research; no warning promotion |
| Pressure tides and circulation | S2 amplitude 1.325 hPa; 30min theoretical harmonic change .346 hPa | Confounding/diagnostic evidence, not storm mechanism attribution |
| Satellite | Common cohort IMERG nearest/area CSI .20108/.21538 hourly, GSMaP .18832/.20000; daily .42007/.43233 and .43116/.45594 | Regional context only; no point heavy-rain replacement or universal product winner |
| Temperature | 30,307 pairs, 4583 hours,195 dates; Hour30 MAE 1.37449 to .81332 C, 14d gain CI [.41696,.71067] | Primary prospective temperature candidate |
| Dewpoint and RH | Joint independent correction Td>T in 1111/30307; raw/capped/log Td 1.1273/.8784/.8690 C; derived RH 7.6803/4.8446/4.5366 pp | Cap primary physical comparator; log secondary, not automatic operational substitution |
| Pressure and wind | Overall MAE .384 to .290 hPa and 2.271 to 1.321 kt; wet pressure .532 to .682 hPa | Secondary; wet/direction limitations |
| Weighting and intervals | Separate cohort equal Hour30 .807890 vs weighted .806777 C; global80 coverage .806553, width 2.608543 C; interval score 3.726066 vs raw 7.653611 | Keep simple family weights, residual interval secondary |
| Low-wind | BS .135964 logistic vs raw .194975, climatology .160567; deterministic guard POD .270/FAR .634 | Probability candidate only; low wind not ICAO calm |
| Rainfall decomposition | Common eight stitched 4219 hours; >=1 mm/h 95 wet/18 median hits/82 union hits; >=5 30/0/4; >=10 15/0/0 | Separate occurrence, timing, intensity and ensemble aggregation |
| Rainfall QM | Raw mean hourly MAE .33503; legacy empirical .46449; DB prior .33503; tested frequency-adjusted .57180 | Do not promote tested maps; seeds excluded; inspect activation states |
| Timing | >=1mm/h 67 wet episodes; mean POD .2537/.4179 within 1/2h, FAR .60 at 2h | Not a cure for occurrence errors |
| Static MOS | 6h BS .095145 vs raw .146816 and matched climatology .098494; no clear incremental climatology skill | Reference |
| Ablation/ML | 6h spread +.26% vs vote+amount, clock +.05%, season -3.84%; 3h spread +1.16% nominal positive CI; LightGBM dev .114866 vs identical ridge .113758 | No ML promotion; keep parsimonious inputs |
| Adaptive MOS | 6h 690 intervals/80 wet; dev-selected disjoint90d intercept BS .086779 vs AWOS .100046 and raw .146626; 60d .084179 but evaluation-selected, fit .842 | Intercept90 primary *historical* candidate; 60/90 rolling sensitivities; 3h dev-selected expanding monthly |
| Physical predictors | Four-member coverage gate failed; individual UKMO moisture BSS +2.52% dev/+4.08% eval vs own rain, nominal positive intervals | Final single multimodel augmentation contrast only |
| Hurdle | Censored >=1mm/6h adaptive pooled CRPS .682396 vs raw .894293 and AWOS .756391; nominal paired 14d gains CI [.127496,.285027] and [.026483,.125528] | Primary historical distribution candidate; pooled dev-selected, rolling180/Gamma no demonstrated added gain |
| Native GFS/ICON, Himawari, hybrid, ERA5 | Bounded decode or synthetic feasibility only | No skill claim; no new acquisitions |

Sources: prior POWER_AND_DURATION_DECISION_20261213.md, POST_ASTRA_ROBUSTNESS.md, NWP_OVERLAP_CANDIDATES.md, SATELLITE_AWOS_SCIENTIFIC_DECISION_20261213.md, ../../retrospective_calibration/REPORT.md (repository path audit/retrospective_calibration/REPORT.md), RAINFALL_THRESHOLD_SENSITIVITY_20261214.md. Recent actual workflow/aggregate pairs: 49297719037/16756651219; 49299025465/16759175001; 49300784041/16757837433; 49303847783/16760900158; 49307008902/16762962677; 49308342386/16760873820. Preserve aggregate arithmetic checks separately from independent raw reproduction. All historic cohorts reused, not prospective; nominal exploratory CIs not multiplicity-controlled. 689 static six-hour blocks vs 690 adaptive from cross-split accumulation; one additional wet case. Do not pool scores across cohorts. Later blocks assigned by end time, so the Jan1 end includes prior-year hours; no use of that end as earlier fit label. Need exact native interval/source semantics before use. Forecast receipt time cannot be inferred from historical initialization or valid time. Raw station data/credentials not exported.

## Parallel closeout

1. Artifact-only evidence audit: six ZIP pins and arithmetic, no raw data; keep existing aggregate evidence while available. This cannot reproduce bootstrap or individual losses.
2. One final six-hour contrast: existing adaptive vote/log mean baseline plus UKMO mean dewpoint depression and RH on identical complete blocks, disjoint prior 90d intercept, past-only monthly origins, same original support rules. Report development and reused 2026 scores, fit coverage, paired 7/14/28d uncertainty. No further historical feature sweep regardless of result. One checkpoint restoration.
3. Protocol preparation below and measurement/source readiness register. No actual model freeze, new source collection, pilot, scheduler, deployment or operational change.

## Draft prospective alignment (not activated)

Retain existing NWP_PROSPECTIVE_PROTOCOL_DRAFT.md and POST_ASTRA_DECISION_REGISTER.md for temperature and local pressure. Temperature primary paired MAE gain proposal >=.15 C, positive lower 95% bound, >=80% scheduled paired coverage. Secondary thermodynamic, wind and interval families as already defined. Local AWOS next60 >=.5mm remains separate with exact t-3min feature endpoint, t-2 cutoff, 65 consecutive minutes, first receipts and pre-target external seal. Do not conflate with NWP rainfall.

Rainfall prospective E2: 00/12 UTC, same seven core feeds/six families as exact-cycle protocol, two IFS share family weight; start with +8h issue / +8h20 independent witness deadline; 6h interval ends +18,+24,+30,+36,+42,+48 (first interval starts +12), secondary 3h targets only after native accumulation and receipts verified. No stitching different initializations or filling missing hours as dry. Train valid AND received <= init-1h, fixed recipe recorded with fit digests. Fit source must be compatible exact-cycle archive, not transplanted fitted coefficients from eight stitched streams. Need test family weights, equal-valid-end support and penalty scaling in authorized development data before freeze. Define disjoint older slopes / trailing 90d intercept, monthly update calendar, wet/dry >=20, >=10 wet dates and >=100 cases as provisional screens, not proof of power; preserve stricter prior protocol support floors where applicable (unique wet ends, training/eval dates), record all fallback and missing slots, raw vote on ineligible fit as separate policy arm. No automatic promotion on fallback-inclusive scores. Baselines same-mask family raw vote and causal prior-year AWOS climatology, calendar +/-30 days same WITA block end smoothed (wet+.5)/(n+1); for CRPS raw ensemble and AWOS hurdle. Primary rainfall candidate adaptive intercept; pooled empirical conditional wet amounts for >=1mm threshold-censored distribution, secondary CRPS. UKMO moisture only after final contrast and preregistration review; no choice from reused 2026 alone. Practical rainfall BSS margins 5% vs raw and 2% vs climatology proposals, not approved; positive lower paired 14d absolute gain CI plus point margins do not prove minimum effect. Define multiplicity/ordered testing, coverage and power before signing. 7/28d sensitivity, >=8 populated blocks, 5000 resamples; preserve calendar blocks of valid ends across repeated cycles. Explicit calibration/reliability, AP, mean probability and threshold diagnostics, no heavy-rain promotion from four cases. Full annual cycle following excluded 7–14 day pilot; six-month blinded support review, preapproved 18/24mo extension by support only. No score-based extension.

### Gates requiring actual evidence and approval

- AWOS logger RA minute vs rolling vs current-hour, :00/:01 reset, hourly end semantics, clock, QNH vs altimeter vs QFF/MSLP, 2min vs 10min wind and true north, sensor exposure/relocation; no assertion of instrument fault.
- Original files and normalized provenance, August conflict, December partial 292 valid/8 missing within span (not current live availability); no silent gap backfill.
- Seven-feed exact source availability, provider native precipitation accumulation units/interval and original initialization, authorized source and label first receipts, actual issue chronology, independent witness and signed custody/retention, expected-slot ledger.
- Training manifest, dependency lock, actual fitted candidate freeze, institutional approval, utility/effect/power thresholds and signed protocol; technical pilot explicitly excluded.
- No live pilot before separate approval. Main, TAF, official warning, calibration weights, new NWP and ERA5 acquisition untouched.

Prospective readiness remains blocked; documentation and offline tests do not satisfy gates. Publication manuscripts are candidates only, novelty and permission require independent review.
