# TITAN design exploration — candidate system

Status: experimental. The published TITAN interface is the reference until a direction is selected.

## Shared visual rules

- Operational precision and restrained colour. Colour indicates selection, freshness, uncertainty or a named meteorological parameter; textual state remains present.
- Use existing semantic tokens for text, surfaces, borders, status and spacing. Body text uses Inter/system sans; values use tabular figures and the existing data face. Use sentence-case headings and clear focus.
- Use visual grouping and separators to reduce repeated containers. Each task retains its current data source, units, valid/observation times, controls and error state.
- Preserve phone layout and progressive disclosure. Show observations and three-hour guidance before secondary sources. Support both desktop and mobile navigation; prefer a 44 px mobile touch target.

## Candidate directions

| Concept | Visual identity | Desktop briefing layout |
| --- | --- | --- |
| Operations console | Deep navy, square edges, restrained cyan, compact instrument readouts | Station and forecast stacked at left; source shortcuts in a right rail; recent trends below |
| Flight desk | Light neutral document surface, fine separators, blue selection, airy data hierarchy | Station and forecast side-by-side, horizontal source strip, recent trends below |
| Forecast board | Dark slate and teal, larger horizontal numerical readouts, section bands | Station across the top, prominent forecast and compact source rail below, recent trends |

Each has a light/dark counterpart. The review switch is opt-in on the experimental branch. Existing production rules remain the baseline.

## Review gate

Compare first-screen visibility, tap access to Himawari IR, station chart switching, source/expiry state, horizontal overflow, reading contrast and desktop data density. Capture same-data screenshots for the baseline and three options. Select one direction before consolidating the main stylesheet, reviewing all workspaces and going through the existing gated publication pipeline.
