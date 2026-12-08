# Unified forecasting workspace

## Issued forecast review and shift report

In Briefing & Triage, import one original WAWP TAF with its full UTC issue date
and official source reference. The card shows the applicable message and keeps
other imports for the tab session. Confirm an invalid, cancelled, NIL or
conflicting message against the station source. The Tanggetada panel displays
BMKG village forecast slots (ADM4 74.01.18.2002) with TITAN rows at matching valid
times. Use Forecast consistency to record the forecaster assessment.

Add up to three chart snapshots from the detailed meteogram or the spatial
viewer. Use Focus to select a map's model, then use Add last viewed map in the
Shift report. Preview and print to PDF, or download the self-contained HTML. The
JSON manifest pairs with the export by report ID and records its forecast
sources, times and chart metadata. Save the finalized report and manifest in
the station's private archive. Notes, imported messages and chart bytes use
bounded tab-session caches with a 12-hour expiry. The dashboard does not upload
the report or encode or transmit a TAF.

## Workspace architecture
Complete the integrated review path: observations → atmospheric diagnostics → spatial models → airport model disagreement → verification. All 25 existing spatial products have diagnostic launch buttons mapped to relevant atmospheric scales and default domains. The same-origin spatial iframe preserves prior valid time/window where available, and its own existing fallback message handles unavailable product-specific times. External global background and official source links remain separate; RASON is not added. Point forecast settings are hidden on multi-scale and observation tabs. The review checklist and report export use the browser session. The safety banner and withheld automated TAF remain unchanged.

Publication captures allowlisted GitHub run metadata and a strictly counts-only prospective shadow artifact. It exposes no individual measurements, forecasts, raw logs, private archive contents or secrets. Missing status remains unavailable. The prospective review thresholds remain 30 distinct verified days and 20 all-fits-active wet valid times; these are research review minima, not promotion criteria. Numerical archive recovery is separately blocked by repeated Drive 403 rateLimitExceeded; storage completion and restore are not claimed. Scheduled delivery and actual third-generation retirement still need observed proof. No additional model acquisition, radar scraping, proxy or permanent external image storage.

New browser tests cover all 25 product IDs, diagnostic navigation, original model/domain selection, manual checklist state, local report and manifest export, reset and evidence display at 390/1440 widths. External source availability remains separate from fixture-based tests.
