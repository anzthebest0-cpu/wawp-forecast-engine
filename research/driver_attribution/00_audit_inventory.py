"""Summarize checked-in and optional offline release snapshots. Writes JSON to stdout."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path


def connect(path):
    # immutable is appropriate only for an offline snapshot with no pending WAL.
    if Path(str(path) + "-wal").exists() and Path(str(path) + "-wal").stat().st_size:
        raise ValueError(f"Offline snapshot has a nonempty WAL: {path.name}")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def query(db, sql):
    result = db.execute(sql)
    return [dict(zip([col[0] for col in result.description], row)) for row in result]


def rain_coverage(db):
    output = []
    for (location,) in db.execute("SELECT DISTINCT location FROM awos_observations"):
        rows = db.execute(
            "SELECT obs_time, rain_1h FROM awos_observations WHERE location=? ORDER BY obs_time",
            (location,),
        )
        hours = dict((datetime.fromisoformat(t), r) for t, r in rows)
        first, last = min(hours), max(hours)
        expected = 1 + (last - first) // timedelta(hours=1)
        missing = null = negative = ongoing = longest = 0
        by_hour = [[0, 0] for _ in range(24)]
        for i in range(expected):
            t = first + timedelta(hours=i)
            rain = hours.get(t)
            missing += t not in hours
            null += t in hours and rain is None
            negative += rain is not None and rain < 0
            valid = rain is not None and rain >= 0
            ongoing = 0 if valid else ongoing + 1
            longest = max(longest, ongoing)
            local = by_hour[(t.hour + 8) % 24]
            local[0] += 1
            local[1] += valid
        output.append(dict(location=location, first_utc=first.isoformat(), last_utc=last.isoformat(),
                           expected_hours=expected, distinct_hours=len(hours), missing_hours=missing,
                           null_rain_hours=null, negative_rain_hours=negative,
                           longest_consecutive_unusable_rain_hours=longest,
                           hours_ge20mm=sum(r is not None and r >= 20 for r in hours.values()),
                           wita_expected_and_valid_rain_by_hour=by_hour))
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--release-db", type=Path)
    args = p.parse_args()
    repo = args.repo
    result = {}
    with closing(connect(repo / "meteologix_data.db")) as db:
        result["checked_in"] = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                                for t in ("meteologix_forecasts", "awos_observations")}
    with closing(connect(repo / "artifacts/qm/qm_runtime.sqlite")) as db:
        result["qm"] = query(db, """SELECT lead_bucket, enabled, source_type, count(*) AS rows,
            min(valid_period_start) AS earliest_training, max(valid_period_end) AS latest_training
            FROM qm_cdfs GROUP BY lead_bucket,enabled,source_type""")
    export = json.loads((repo / "docs/data/retrospective_verification.json").read_text())
    result["paired_export"] = {k: export[k] for k in (
        "observation_hours", "verified_bundles", "planned_cycles", "accepted_cycles",
        "conflicting_cycles", "paired_start_utc", "paired_end_utc", "rain_threshold_mm_h")}
    if args.release_db:
        with args.release_db.open("rb") as f:
            result["release_database_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        with closing(connect(args.release_db)) as db:
            result["integrity"] = db.execute("PRAGMA quick_check").fetchone()[0]
            result["hourly_rain"] = rain_coverage(db)
            result["retained_minute_rows"] = db.execute("SELECT count(*) FROM awos_observations_1min").fetchone()[0]
            result["meteologix"] = query(db, """SELECT location, model, count(*) AS rows,
                min(run_init_utc) AS first_init_label, max(run_init_utc) AS last_init_label
                FROM meteologix_forecasts GROUP BY location, model""")
            result["receipts"] = query(db, """SELECT count(*) AS rows, min(retrieved_at_utc) AS first_retrieval,
                max(retrieved_at_utc) AS last_retrieval FROM openmeteo_collection_receipts""")
            result["forecast_rows"] = query(db, """SELECT forecast_time_basis, count(*) AS rows,
                min(run_init_utc) AS first_init_label, max(run_init_utc) AS last_init_label,
                min(lead_hours) AS min_stored_lead, max(lead_hours) AS max_stored_lead
                FROM openmeteo_forecasts GROUP BY forecast_time_basis""")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
