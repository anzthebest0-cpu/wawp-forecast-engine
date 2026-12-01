# BMKG satellite source review — 1 December 2026

The published BMKG image viewer is used for meteorologist review, not as
numerical observations, airport thunderstorm detection, TAF automation or
an official warning trigger. The original source image, logo and legend
are preserved; no persistent image archives or background polling are added.

At approximately 05:05–05:07 UTC (13:05–13:07 WITA), the official product
pages rendered the following original images. The timestamps below were
read from the maps rather than from the HTTP retrieval time or page clock.

| Product | Scope offered by selected page | Printed UTC source time | Approximate age at check | Decision |
|---|---|---|---:|---|
| RDCA | Region 3, including Sulawesi | 04:40 | 26 min | Include |
| Rainfall Potential | Sulawesi Tenggara | 04:50 | 17 min | Include |
| Lightning distribution | Indonesia, 10-min detection window | 04:40–04:50 (printed 11:40–11:50 WIB) | 16 min from end | Include |
| Convective Cloud Coverage | Indonesia only | 04:40 | 26 min | Include as regional context |
| Cloud Top Height | Indonesia only | 04:40 | 27 min | Include as regional context |
| Cloud Type | Indonesia only | 04:40 | 27 min | Include as regional context |
| GSMaP Rainrate Hourly | Indonesia only | 18 November 2026, 06:00 UTC | ~13 days | Exclude: stale |

Source links are the URLs exposed by the official area selectors, not
guessed filename patterns. Regional Rainfall Potential has useful provincial
detail; national classifications have less airport-scale readability.
The three cloud classification products are described by BMKG as hourly.
One observation of the latest images does not establish their long-run
availability or update cadence. No numerical lightning or cloud feed was
verified. The interactive radar and lightning links, existing IR/WV,
and dated CB forecast animation remain available.

On selection, request one original image using the existing cache-busting
review mechanism; no other products are loaded. On failure, hide the
image and offer its original provider link. Display a received-image
time separately from source validity. Manual printed time review converts
the lightning window end from WIB to UTC (including midnight rollover);
all other added products use the printed UTC time. Entering WITA in the
lightning field would be incorrect. Review age limits are internal TITAN
guardrails, not BMKG validity periods: 45 min for RDCA, 30 min for
Rainfall Potential and the lightning window end, 90 min for the hourly
national cloud products. A successful fetch never implies current evidence.

See [official BMKG satellite catalog](https://www.bmkg.go.id/cuaca/satelit).
