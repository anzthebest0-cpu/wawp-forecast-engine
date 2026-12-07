"""Read archived model cycles and acquire matching IFS 0.25-degree profiles.

All downloads belong to a retrospective replay, with provider initialization
and actual retrieval recorded separately. A rate-limit response stops the
entire collection. Raw payloads stay in the local research input directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.archive_single_runs import Pacer, URL
from src.retrospective_observations import read_extended_obs
from src.retrospective_verification import (
    CORE, forecast_value, load_runs, observation_at,
)
from src.scrape_openmeteo import LATITUDE, LONGITUDE

MODEL = "ECMWF_HRES"
PROVIDER_MODEL = "ecmwf_ifs025"
LEADS = range(12, 25)
UNITS = {
    "precipitation": "mm",
    "temperature_850hPa": "°C",
    "temperature_700hPa": "°C",
    "temperature_500hPa": "°C",
    "relative_humidity_850hPa": "%",
    "relative_humidity_700hPa": "%",
    "relative_humidity_500hPa": "%",
    "wind_speed_925hPa": "m/s",
    "wind_direction_925hPa": "°",
    "total_column_integrated_water_vapour": "kg/m²",
}


def payload_value(payload, field, lead, expected_unit):
    if payload["hourly_units"].get(field) != expected_unit:
        return None
    values = payload["hourly"].get(field, [])
    if lead >= len(values):
        return None
    value = values[lead]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if field.startswith("relative_humidity") and not 0 < value <= 100:
        return None
    if field.startswith("wind_speed") and value < 0:
        return None
    if field.startswith("wind_direction") and not 0 <= value <= 360:
        return None
    if field == "total_column_integrated_water_vapour" and value < 0:
        return None
    return float(value)


def load_cohort(inputs):
    obs, provenance = read_extended_obs(inputs / "obs", inputs / "checkpoint.db.zst")
    runs, planned, conflicts, bundles = load_runs(inputs / "historical", min(obs), max(obs))
    cycles = {}
    for init in sorted({t for _, t in planned}):
        payloads = [runs.get((model, init), (None, None))[1] for model in CORE]
        if any(p is None for p in payloads):
            continue
        if any(observation_at(obs, init + timedelta(hours=lead), "precipitation") is not None
               and all(forecast_value(p, lead, "precipitation") is not None for p in payloads)
               for lead in LEADS):
            cycles[init] = payloads
    source_hashes = []
    for directory, pattern in (("historical", "single-runs-*.zip"), ("obs", "000HLY.*.dat")):
        for file in sorted((inputs / directory).glob(pattern)):
            with file.open("rb") as stream:
                source_hashes.append((directory + "/" + file.name,
                                      hashlib.file_digest(stream, "sha256").hexdigest()))
    audit = {
        "observation_provenance": provenance,
        "observation_hours": len(obs),
        "bundles": bundles,
        "planned_model_cycles": len(planned),
        "accepted_model_cycles": len(runs),
        "conflicting_model_cycles": len(conflicts),
        "eligible_core_cycles": len(cycles),
        "source_manifest_sha256": hashlib.sha256(
            json.dumps(source_hashes, separators=(",", ":")).encode()).hexdigest(),
        "source_manifest_files": len(source_hashes),
    }
    return obs, cycles, audit


def profile_path(folder, init):
    return folder / (init.strftime("%Y%m%dT%H%MZ") + ".json")


def validate(payload, init, archived):
    if payload.get("utc_offset_seconds") != 0 or payload.get("error"):
        raise ValueError("provider error or non-UTC response")
    for field in ("latitude", "longitude"):
        if abs(float(payload[field]) - float(archived[field])) > 1e-5:
            raise ValueError("provider grid changed from archived response")
    expected = [(init + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")
                for h in range(25)]
    if payload["hourly"]["time"] != expected:
        raise ValueError("unexpected time axis")
    comparisons = [lead for lead in LEADS
                   if forecast_value(archived, lead, "precipitation") is not None]
    if not comparisons:
        raise ValueError("no comparable archived precipitation")
    for lead in comparisons:
        original = forecast_value(archived, lead, "precipitation")
        recovered = payload_value(payload, "precipitation", lead, "mm")
        if recovered is None or abs(original - recovered) > 1e-6:
            raise ValueError("archived hourly precipitation cross-check failed")


def load_profile(path, init, archived):
    record = json.loads(path.read_text())
    if record["initialization_utc"] != init.isoformat() or record["provider_model"] != PROVIDER_MODEL:
        raise ValueError("cached identity mismatch")
    if record["status"] != "accepted":
        return record, None
    body = record["payload_utf8"].encode("utf-8")
    if hashlib.sha256(body).hexdigest() != record["sha256"]:
        raise ValueError("cached checksum mismatch")
    payload = json.loads(body)
    validate(payload, init, archived)
    return record, payload


def acquire(init, archived, folder, pacer, retry_transport=False):
    path = profile_path(folder, init)
    if path.exists():
        record, _ = load_profile(path, init, archived)
        if not retry_transport or record["status"] not in ("transport_error", "rate_limited"):
            return record["status"]
    record = {"initialization_utc": init.isoformat(), "provider_model": PROVIDER_MODEL}
    if not pacer.wait():
        return "not_attempted_rate_limit"
    url = URL + "?" + urllib.parse.urlencode({
        "latitude": LATITUDE, "longitude": LONGITUDE, "models": PROVIDER_MODEL,
        "run": init.strftime("%Y-%m-%dT%H:%M"), "hourly": ",".join(UNITS),
        "forecast_hours": 25, "timezone": "UTC", "wind_speed_unit": "ms",
        "precipitation_unit": "mm", "temperature_unit": "celsius",
    })
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "wawp-driver-research/1.0"})
        with urllib.request.urlopen(req, timeout=32) as response:
            body = response.read(512 * 1024 + 1)
        if len(body) > 512 * 1024:
            raise ValueError("response too large")
        payload = json.loads(body)
        validate(payload, init, archived)
        record.update(status="accepted", payload_utf8=body.decode("utf-8"),
                      sha256=hashlib.sha256(body).hexdigest())
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            pacer.stop.set()
            record.update(status="rate_limited", http=exc.code,
                          retry_after=exc.headers.get("Retry-After"))
        elif exc.code in (400, 404, 422):
            record.update(status="provider_rejected", http=exc.code,
                          reason=exc.read(400).decode(errors="replace"))
        else:
            record.update(status="transport_error", http=exc.code)
    except (OSError, TimeoutError) as exc:
        record.update(status="transport_error", reason=str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        record.update(status="validation_rejected", reason=str(exc))
    record["retrieved_at_utc"] = datetime.now(timezone.utc).isoformat()
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(record, ensure_ascii=False))
    temp.replace(path)
    return record["status"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path)
    p.add_argument("--retry-transport", action="store_true")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--interval", type=float, default=1.5)
    args = p.parse_args()
    if not 1 <= args.workers <= 8 or args.interval < 0.75:
        p.error("Use at most eight workers with at least 0.75 seconds between starts")
    _, cycles, audit = load_cohort(args.inputs)
    print(json.dumps(audit), flush=True)
    folder = args.inputs / "profiles"
    folder.mkdir(exist_ok=True)
    pacer = Pacer(args.interval)
    from collections import Counter
    counts = Counter()
    model_index = CORE.index(MODEL)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(acquire, init, payloads[model_index], folder, pacer,
                                   args.retry_transport): init for init, payloads in cycles.items()}
        for finished in as_completed(futures):
            status = finished.result()
            counts[status] += 1
            n = sum(counts.values())
            if n % 20 == 0 or n == len(futures) or status == "rate_limited":
                print(f"{n}/{len(futures)} {dict(counts)}", flush=True)


if __name__ == "__main__":
    main()
