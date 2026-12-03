# WAWP scenario shadow research

Experimental only. Never publishes warnings or probabilities and never writes the production forecast database. The trial workflow runs only on this research branch; it does not schedule continuous collection.

## Local use

Install `requests eccodes numpy satpy==0.58.0 pyresample pandas`. From the repository root, run `python -m unittest discover -s research -p test_scenario_shadow.py`.

Create an isolated, persistent SQLite file and an empty, distinct capture directory for each run. `python research/scenario_shadow_capture.py --db shadow.db --out issue_001 --issue-only` acquires a published native GFS 00/12 UTC run and freezes four future complete 3h windows. Actual collection receipt is recorded. Read `issue_001/issued_scenario.json` before seeing the observation context.

For the first complete 3h window, log a model-only forecaster judgement, optionally then an observation-updated judgement. Example syntax only:

```sh
python research/scenario_shadow.py --db shadow.db judge ID --stage nwp_only --decision no --note 'Model-only reasoning'
python research/scenario_shadow_capture.py --db shadow.db --out obs_001 --observe-only --awos-json authorized_awos.json
python research/scenario_shadow.py --db shadow.db judge ID --stage obs_updated --decision abstain --agreement unconfirmed --note 'Actual observation reasoning'
```

`yes/no/abstain` refer to whether any *completed observation hour* within the first future 3h window reaches 10 mm. Both judgements must occur before its start. The second requires the first, and fresh post-baseline evidence is required to record `supported` or `weakened`. Self-attested baseline blinding is not enforced by software. Direct model QPF occurrence is a distinct descriptive target, not a heavy-rain probability. Satellite and AWOS remain observational context, not automatic triggers.

AWOS server requests are made normally, with no falsified origin or alternate route. A rejection is recorded as unavailable. The optional local JSON must be an authorized normalized `titan-local-awos-v1` feed. Do not publish private station data or use current-hour rainfall accumulation as a completed hourly label.

Import verified, completed gauge CSV data with `end_utc,rain_mm` (hour-ending UTC ISO timestamp, mm; blank for missing):

```sh
python research/scenario_shadow.py --db shadow.db hourly verified_hourly.csv --source 'WAWP quality-controlled hourly archive'
python research/scenario_shadow.py --db shadow.db assess ID --output assessment.json
python research/scenario_shadow.py --db shadow.db summary --output paired_summary.json
```

Records are timestamped and immutable; duplicate imports are idempotent, conflicts require explicit adjudication. All three hours must be known for a completed 3h outcome. Missing data are not zero. Paired summary uses the earliest issued scenario per first-window start, reports missing outcomes and missing/abstained decisions, and counts independent paired heavy episodes with at most two intervening complete hours. At least 30 paired independent heavy episodes plus adequate ordinary-weather negative cases and block uncertainty are required before confirmatory skill assessment. No new features should be chosen from the same test cohort.

Before activating ongoing collection: authorize a legitimate read-only AWOS server route (or local export), confirm private durable study storage and completed hourly data access. Keep this separate from production, with independent logging and no alert dispatch.
