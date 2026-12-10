# Phase 5A — historical tendency climatology and rainfall signatures

Status: implemented; full historical execution pending verification. Research-only branch. No production code changes or automatic event classification.

## Inputs and eligibility

QC run 48530553110 retained 2,713,462 minute timestamps across 1,914 accepted daily files. 78 days missing, 3 withheld headers and one conflicting Drive/release file. Four mismatched legacy minute/hour rain boundaries. Accepted header configurations: 1,231 36L legacy files, 14 36 legacy-unit files, 669 36 explicit-degree files. Legacy direction columns labelled kt, not deg. Preserve era separation in descriptive climatology; only explicit-degree direction enters sector/circular statistics, and source bearing reference remains unverified. WS and thermodynamic fields may be compared in an exploratory cross-era transfer test but this does not establish sensor equivalence. No gust predictor.

## Design

- Sample exact quarter-hour timestamps, compute endpoint differences over 5/15/30/60/120 minutes, require valid values and same header configuration across midnight. Do not interpolate missing endpoints; no claim of continuous-window coverage. For direction use absolute shortest circular change and minimum 2 kt at both endpoints, only explicit degree metadata.
- Summarize empirical q05/q25/median/q75/q95 by header, month, WITA hour, split and previous-hour rainfall regime (zero, positive or unknown), with at least 20 distinct local dates per group. Wind-sector frequencies at explicit-degree timestamps (west 225–315, east 45–135, speed >=2 kt); no physical breeze attribution. These are sampled tendency distributions, not all-minute event frequencies.
- At exact hourly issue t, next-hour rainfall target >=1.5 mm; require three preceding observed dry hours, and minute/hour agreement at all four boundaries. Light rain below threshold is negative. Future boundary confirmation is retrospective label QC, not a predictor. Features are current state and trailing differences only. Exact 5/15/30/60/120-minute endpoints required on the common comparison subset. Rainfall snapshots never summed. Report lost eligibility/positive counts. Original monthly hourly data take precedence over checkpoint. No cross-split target.
- Fixed models: smoothed empirical month/hour climatology (20 pseudo-observations at overall training rate); regularized logistic regression with current thermodynamic/wind-speed state plus cyclic month and hour; same with all trailing tendencies. Standardization fitted on development only. Same complete cases; no direction or gust input; no NWP verification in this phase.
- Local-date years through 2024 fit; 2025 selects CSI threshold over predeclared finite probability grid if >=20 positive hours and >=15 positive days; otherwise threshold withheld. 2026 (previously inspected) retrospective test only, report all fixed candidates, stratify by header. AP, AUC, Brier, POD/FAR/CSI, counts and paired day-block bootstrap Brier improvement interval (500 replicates, only >=20 positive days). No model selection on test and no automatic operational promotion. Block CI is exploratory, not proof of independence across weather episodes.
- Chronological forecast probabilities estimate this conditional threshold event only; not literal rain onset minute, thunderstorms, gust fronts, or unconditional rain probability. Independent prospective evaluation and sensor metadata confirmation required.

## Execution

Run via WAWP Full Minute Archive and Meteorological Signature Research on codex/local-weather-signature-research. Read existing private Drive and older release, validate QC and synthetic contracts, use ephemeral runner workspace, export only qc.json and signatures.json aggregate results (30-day retention). No raw observations, fitted models, or operational databases committed. Prior transfer took about 36 minutes; timeout 75 minutes to permit the expanded analysis, no extra operational collection or storage.

Next gates: inspect actual coverage by era and split, compare tendency model vs state-only and climatology, assess reliability and conditional selection bias; study wind reversal timing separately with verified direction metadata and prospective evaluation; acquire independent METAR/SPECI/thunderstorm labels. No operational changes until evidence supports them.
