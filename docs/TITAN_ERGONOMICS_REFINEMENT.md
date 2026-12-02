# TITAN operational ergonomics refinement

Scope: presentation and navigation only. Forecast generation, weighting, model selection, point eligibility contract, spatial product semantics, observation source contracts and historical verification remain unchanged.

| Priority | Change |
| --- | --- |
| P0 | One point status from the manifest and available valid hours; collection time and expiry are separate UTC fields. Expired guidance is cleared without destroying observation mounts or reloading the document. |
| P1 | Open atmospheric charts are placed together for comparison; a single open chart uses the available width, while two source charts fit side by side on the duty laptop. Native diagnostic frames use the full row. Hide removes the embedded media. Original images, source links and printed validity/units remain intact. |
| P1 | Unified meteogram uses aligned clock-hour ticks with separate date labels, selected UTC/WITA axis and fewer mobile ticks. Detailed chart axes use a reduced mobile tick budget. |
| P1 | All workspace changes reset the content and page scroll while leaving selected settings and handover notes in place. |
| P2 | A labeled native mobile section selector replaces the horizontal scrolling navigation on narrow viewports. The desktop sidebar and workspace sub-views remain available. |
| P2 | Compact 1366 × 768 spacing, consistent control sizing, chart headings, and keyboard focus indications. |
| P3 | Station Observations and Nowcast & Remote Sensing are separate adjacent operations workspaces following forecaster feedback. The latter opens without station history, prioritizes monitoring products, places official warning links near the top and uses a grouped native product selector on mobile. Briefing shortcuts open the relevant workspace directly. |

Reference exports and atmospheric media retain on-demand loading. A successful retrieval is not proof of chart freshness or validity. Automated TAF remains withheld.

Validation: `node tests/test_preview_ui.js`, `node tests/test_analysis_workspace.js`, JavaScript syntax checks, and `scripts/test_titan_ergonomics_refinement.cjs` (synthetic browser fixtures for 360, 390, 1366 and 844-pixel viewports plus an elapsed-expiry case). The browser fixture also checks that reference exports and collapsed chart media are not requested. Existing browser checks continue to exercise actual ApexCharts separately.
