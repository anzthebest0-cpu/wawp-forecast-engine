"""Read-only recovery of verified WAWP hourly observations for research."""
from __future__ import annotations

import hashlib
import math
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.shadow_research import read_obs

CHECKPOINT_SHA256 = "96cff9544501828db36a62aaad54d2fe536739d5705a87a51be267531419deaa"
LOCATION = "Bandara_Sangia_Ni_Bandera"
COLUMNS = {
    "temperature_2m": "temperature",
    "dew_point_2m": "dewpoint",
    "pressure_msl": "pressure",
    "wind_speed_10m": "wind_speed",
    "wind_direction_10m": "wind_dir",
    "precipitation": "rain_1h",
}
START = datetime(2026, 4, 1, tzinfo=timezone.utc)


def merge_verified_rows(original, recovered):
    """Use original text exports wherever they exist; never fill their gaps."""
    cutoff = min(original)
    overlap = set(original) & set(recovered)
    comparable = dict.fromkeys(COLUMNS, 0)
    for t in overlap:
        for field in COLUMNS:
            a, b = original[t][field], recovered[t][field]
            if a is None or b is None or not math.isfinite(a) or not math.isfinite(b):
                continue
            if abs(a - b) > 1e-6:
                raise ValueError(f"Checkpoint observation mismatch: {field}, {t.isoformat()}")
            comparable[field] += 1
    if len(overlap) < 24 or min(comparable.values()) < 24:
        raise ValueError("Insufficient cross-source observation overlap")
    earlier = {t: values for t, values in recovered.items() if START <= t < cutoff}
    return {**earlier, **original}, {
        "original_hourly_records": len(original),
        "recovered_checkpoint_hourly_records": len(earlier),
        "checkpoint_overlap_hours": len(overlap),
        "overlap_equal_values_by_parameter": comparable,
        "checkpoint_sha256": CHECKPOINT_SHA256,
        "checkpoint_source": "verified September 2026 database, preserved by storage-only cutover",
    }


def read_extended_obs(folder, checkpoint=None):
    original, _ = read_obs(folder)
    if not original:
        raise ValueError("Original AWOS archive is empty")
    if checkpoint is None:
        return original, {"original_hourly_records": len(original), "recovered_checkpoint_hourly_records": 0}
    checkpoint = Path(checkpoint)
    with checkpoint.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != CHECKPOINT_SHA256:
            raise ValueError("Unexpected compressed checkpoint identity")
    with tempfile.TemporaryDirectory(prefix="wawp-retro-checkpoint-") as temp:
        database = Path(temp) / "source.db"
        subprocess.run(["zstd", "-d", "--no-progress", str(checkpoint), "-o", str(database)], check=True, stdout=subprocess.DEVNULL)
        recovered = {}
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Checkpoint SQLite integrity check failed")
            conn.row_factory = sqlite3.Row
            sql = "SELECT obs_time, " + ", ".join(COLUMNS.values()) + " FROM awos_observations WHERE location=? AND obs_time>=? ORDER BY obs_time"
            for row in conn.execute(sql, (LOCATION, START.strftime("%Y-%m-%d %H:%M:%S"))):
                t = datetime.fromisoformat(row["obs_time"])
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)
                elif t.utcoffset() != timedelta(0):
                    raise ValueError("Checkpoint timestamps must be UTC")
                if t in recovered or t.minute or t.second or t.microsecond:
                    raise ValueError("Duplicate or nonhourly checkpoint timestamp")
                recovered[t] = {field: row[col] for field, col in COLUMNS.items()}
        return merge_verified_rows(original, recovered)
