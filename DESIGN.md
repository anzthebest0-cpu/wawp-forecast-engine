# TITAN — Flight Desk design system

Selected 5 December 2026. Flight Desk uses the side-by-side station and forecast layout in both themes, with Forecast Board's teal-accented dark palette for night shifts.

## Shared visual rules

- Operational precision and restrained colour. Colour indicates selection, freshness, uncertainty or a named meteorological parameter; textual state remains present.
- Use existing semantic tokens for text, surfaces, borders, status and spacing. Body text uses Inter/system sans; values use tabular figures and the existing data face. Use sentence-case headings and clear focus.
- Use visual grouping and separators to reduce repeated containers. Each task retains its current data source, units, valid/observation times, controls and error state.
- Preserve phone layout and progressive disclosure. Show observations and three-hour guidance before secondary sources. Support both desktop and mobile navigation; prefer a 44 px mobile touch target.

## Themes and hierarchy

| Element | Light | Dark |
| --- | --- | --- |
| Page | #f3f3ef | #101d20 |
| Panel | #fdfdfa | #18282d |
| Control | #e9edf0 | #2b4047 |
| Text | #182a39 | #f1f8f7 |
| Selection | #174979 | #83dccb |

Both modes use the same layout and retained theme preference. The station and three-hour outlook are side by side above a horizontal source strip on desktop. On a phone, the station precedes the outlook and imagery shortcut, then the source strip. Value cells use tabular, legible figures. The spatial viewer uses the same palette while retaining the original raster, colourbar and valid times.

## Review gate

Check first-screen visibility, tap access to Himawari IR, station chart switching, source/expiry state, horizontal overflow, reading contrast, desktop data density and theme persistence. Run the existing browser regression and gated publication pipeline. Preserve operational data and source contracts.
