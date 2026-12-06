# WAWP archived-cycle verification

The dashboard's new model verification view uses an aggregate, frozen
retrospective export produced from the original monthly WAWP hourly archive
and the checksummed explicit-cycle provider Single Runs bundles. The first
export was produced on 6 December 2026 from 80 verified bundles and 3,029
original hourly timestamps (1 August to 5 December UTC). Of 2,142 planned
model-cycle combinations with potential overlap, 2,075 were accepted and zero
had conflicting hashes. Common paired valid-time coverage ends 27 November
UTC. Earlier model bundles do exist; original hourly files for April–July
were not present in the accessed AWOS inbox.

## Alignment and interpretation

- Compare raw model and original AWOS values at the same UTC valid hour.
  Precipitation is the one-hour interval ending at that timestamp and pressure
  is MSL forecast versus QFF. Missing and invalid values are excluded.
- Use explicit 00/12 UTC initializations only, grouped into inclusive lead
  bands 12–24, 25–48, 49–72 and 73–96 hours. Collection time and historical
  dissemination time are distinct; actual past receipt is not established.
- Require every member in a selected seven-model or nine-model cohort to
  have the parameter for the same initialization and valid hour. The
  availability table uses the planned archive cycles before common filtering.
- Report pair counts, distinct valid hours and distinct WITA days. Repeated
  valid hours across cycles are dependent. Diurnal bins use WITA. Seasons
  are fixed Nov–Apr and May–Oct to match the existing climatology definition.
- At least 20 pairs and ten distinct days per bin are required for descriptive
  metrics. Zero bias is valid; bins without sufficient support omit scores.
  Signed direction errors wrap to [-180, 180); mean bias is circular and
  calm observations/forecasts are excluded.
- MAE and RMSE describe error magnitude. For non-circular mean bias and
  paired MAE differences relative to GFS, an exploratory 95% interval
  resamples WITA calendar-week blocks (500 replicates; at least eight weeks).
  It is not a prospective performance or model-promotion decision.
- Hourly precipitation event threshold is 1.5 mm/h per the existing shadow
  meteorological contract. POD, FAR and CSI require at least ten observed wet
  days per group; no-event denominators remain missing. Rain-onset and gust
  timing still require sufficient verified episodes and a compatible gust
  observation record. Issued TAF verification is a separate task.

## Reproduction and maintenance

Run from repository root:

```sh
PYTHONPATH=. python -m src.retrospective_verification \
  --historical /path/to/verified-single-runs \
  --obs /path/to/original-hourly-awos \
  --out docs/data/retrospective_verification.json
```

Alternatively run the main-branch **WAWP Retrospective Verification** workflow
to fetch the existing private inputs read-only and produce the aggregate-only
artifact. Review the sample coverage and update all seven export files together
before releasing a new snapshot. Each of the six compressed per-parameter
files carries the same export generation identifier as the metadata file.
The dashboard rejects mismatched generations. No raw station files, forecast
source payloads, private archive identifiers, calibration or TAF changes
are included in the public export.
