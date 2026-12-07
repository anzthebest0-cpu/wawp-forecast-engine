# Kolaka atmospheric drivers | research replay

Run these scripts on offline copies. Each script reads its inputs and writes JSON to standard output. The existing Python forecast pipeline does not import these scripts.

## Reproduction

The review used Python 3.12.16, NumPy 2.3.5, pandas 2.2.3, SciPy 1.17.0, and Poppler pdftotext. From the repository root, set the input paths to the corresponding files.

```bash
python research/driver_attribution/00_audit_inventory.py --release-db /path/to/rolling.db > phase0.json
python research/driver_attribution/01_check_pomalaa_table.py /path/to/article.pdf > pomalaa_table.json
python research/driver_attribution/04_mjo_lightning_pilot.py /path/to/lightning_package.zip /path/to/rmm.txt > mjo_pilot.json
```

The audited release is the December 7 WITA snapshot named wawp_forecasts-47707390697-1.db.zst in the latest-db release. Verify the compressed SHA-256 ee57031d42cf427e5e3a878550a3e869229e75cb3612564c47afaa6d9aa1d1d2 before decompressing. The inventory covers the compact snapshot and the checked-in verification export. Separate historical segments and inbox exports can extend coverage. Collection-time labels and provider initialization require distinct fields.

The Pomalaa check reads Table 1 directly from the [source PDF](https://journal.foundae.com/index.php/ijhes/article/download/557/276). It uses the table's months even where the narrative disagrees. Confirm the underlying measurement window with the daily gauge logs before adopting an Rx1day label.

The private lightning package contains inputs/Hourly_2014_Oct2026.npz. Its SHA-256 is a5f97ec71e2d9d6c6449d3d86d68dbef1b3814c0cf704e0eab6fb9b0b5ec0ba9. Obtain the official [BoM daily RMM series](https://www.bom.gov.au/clim_data/IDCKGEM000/rmm.74toRealtime.txt). The reviewed snapshot ends 5 December 2026. Its full-file SHA-256 is ecdd3390e2989367fb3fca374f3e5fb1e8548d8248d25c48a930db7c600ad908. An updated file may change hash when new days are appended.

## Pilot estimand

At each site, estimate the probability of one or more provider-detected lightning hours during 12:00–17:59 WITA, given same-day RMM amplitude ≥1 and phase 4 or 5, or given amplitude <1. Other active phases are outside this comparison. Both sites use the same days in 2014–2025. Require all six hourly flags. Standardize each group's monthly risks to common calendar-day weights. Weak-MJO days retain the natural distribution of RMM phases. This retrospective contrast conditions on calendar month. It does not establish causal influence or issuance-time forecast skill.

Percentile intervals jointly resample whole years, with 15- and 30-day circular-block sensitivity. Sum event and exposure counts before estimating risks in each replicate. A missing month/group makes the fixed-weight estimate undefined. The output records usable replicates, raw event-day counts and monthly support. Independent MJO event counts require a separate propagation definition; consecutive active-phase spells alone do not establish independence.

## Operational evidence still needed

Use separate lightning, aerodrome TS, TSRA, VCTS and gauge rainfall targets, each with a documented reporting window. Pair the archived TITAN baseline with predictors demonstrably available at issue time. Compare the hybrid with both the issued baseline and a baseline-only recalibration fitted on the same folds. Reserve prospective cases after protocol freeze for the promotion decision.

## WAWP rainfall pilot (7 December 2026)

See [rainfall pilot report](RAIN_PILOT_REPORT.md) and [aggregate evidence](rain_replay_result.json).

Provide the exact archived Single Runs bundles under `inputs/historical/`, original
monthly AWOS text files under `inputs/obs/`, and verified September recovery
checkpoint `wawp_forecasts-45206519366-1.db.zst` as `inputs/checkpoint.db.zst`.
The existing retrospective observation loader verifies the checkpoint SHA-256
and its overlap with original observations. Existing archive validation verifies
all bundle members before selecting the seven-model common cohort.

From the repository root:

```bash
PYTHONPATH=. python research/driver_attribution/05_wawp_rain_profiles.py /path/to/inputs
PYTHONPATH=. python research/driver_attribution/06_wawp_rain_replay.py /path/to/inputs --output /path/to/result.json
PYTHONPATH=.:research/driver_attribution python -m unittest discover -s research/driver_attribution -p 'test_wawp_rain_replay.py'
```

The downloader uses one official provider request per eligible IFS 0.25° cycle,
records retrieval and initialization separately, validates grid and valid time,
checks archived hourly rain equivalence and retains accepted raw payload hashes.
Following an HTTP 429, wait for the provider's applicable reset before a fresh
collection attempt. Explicitly use `--retry-transport` to retry failed transport
and rate-limited cycles after that reset. Validation rejection is terminal for
the tested identity. Review any changed response contract before revising it.
The replay can run without downloads to evaluate the archived surface fields.

The research model uses Python 3.12, scikit-learn 1.8.0 and NumPy. The target
is the existing 1.5 mm/h threshold at valid-hour interval end. Both competing
classifiers fit regularized logistic regression on the exact same training
cases with fold-specific standardization. Weekly chronological fits use only
observations valid at least an hour before that week's first initialization.
The primary profile model adds K-index, column water vapour, mean 700/500 hPa
RH and the 925 hPa eastward wind component. Eastward wind is an explicitly
approximate onshore proxy, pending coastline-normal validation.
