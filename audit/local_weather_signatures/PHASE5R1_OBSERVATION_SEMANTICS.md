# Phase 5R1 — Observation semantics gate

Following Carbon's conceptual audit and the repository-level adjudication, retain all existing research as exploratory. Do not perform new predictive fitting until measurement semantics and target definitions are resolved. This is an isolated research audit, not an independent external reproduction.

## Questions
- Does the minute RA field behave consistently with hour-ending snapshot, prior-minute snapshot, minute increments or clock-hour cumulative behavior? Compare candidate summaries against original and checkpoint hourly rain independently, including complete wet windows rather than predominantly dry agreement. Count decreases within an hour and at boundaries. These tests may reject hypotheses but cannot uniquely certify rolling-window or other firmware semantics; require instrument/export documentation and independent tipping-bucket evidence before reconstructing subhourly amounts.
- Is the timestamp interpretation plausible? Inspect mean solar irradiance by file-clock hour, header and year under UTC/WITA interpretations. This is a plausibility check, not proof of UTC or an authorization to shift timestamps.
- What is encoded QNH granularity? Report tenths-digit distribution and exact adjacent-minute delta histograms; distinguish quantization from physical accuracy. Only same-header adjacent timestamps; no cross-gap interpolation.
- How are calm, zero/360 and missing direction represented? Report by header/year, leave legacy unit ambiguity unresolved. Header equality is not sensor identity.
- Does field availability differ between wet and dry observed hourly boundaries? Report original/checkpoint provenance separately, condition on available hourly labels within accepted minute days. Missingness mechanism cannot be determined from this alone; explicitly do not infer missing storm counts or missing-at-random.
- Original monthly hourly copies take precedence over checkpoint; fail on different original copies rather than silently choosing one. Existing minute conflict rejection and physical checks remain in effect.

## Gates
1. No subhourly event labels before verified rain semantics. If ambiguous, retain existing hourly label research and seek AWOS manufacturer/export configuration evidence.
2. No new fitting, thresholds, direction reinterpretation or timestamp correction based solely on aggregate plausibility.
3. Phase 5R2 will separately compare defensible occurrence, onset, persistence and redevelopment targets, with field-specific availability and episode clustering. Retain the original onset target as a specialized sensitivity. Prospective independent evaluation is required.
4. Harmonic pressure and local mechanisms follow only after integrity findings, with raw and existing month/hour anomaly comparators. Cold pool signatures are candidates, not causal proof.

## Resources
One read-only full archive pass over existing June 2021–November 2026 daily files, original hourly and pinned checkpoint. Necessary to compare years and header changes; reuse prior transfer and parser contracts. Publish aggregate histograms and counts only, delete runner temporaries. No provider downloads, R2 changes, production changes, or permanent raw observation copies. Keep existing storage monitoring active.
