"""Publish only the public BMKG village forecast fields used by TITAN.
No credentials, no browser CORS dependency, no synthetic or stale forecast fallback.
"""
import datetime as dt
import json
import math
import pathlib
import sys
import urllib.request

LOCATION = "74.01.18.2002"
SOURCE = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={LOCATION}"
SCHEMA = "titan-bmkg-tanggetada-v1"
UTC = dt.timezone.utc
DAY = dt.timedelta(days=1)

def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Missing UTC timestamp")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S+00:00", "%Y-%m-%d %H:%M:%S+00:00"):
        try:
            return dt.datetime.strptime(value, fmt).replace(tzinfo=UTC)
        except ValueError:
            pass
    raise ValueError("Invalid UTC timestamp")

def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None

def snapshot(payload, now):
    if payload["lokasi"]["adm4"] != LOCATION:
        raise ValueError("Unexpected village")
    rows = []
    for day in payload["data"][0]["cuaca"]:
        for row in day:
            try:
                valid, analysis = timestamp(row["utc_datetime"]), timestamp(row["analysis_date"])
                if analysis > valid or analysis > now:
                    continue
                clean = {"utc_datetime": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "analysis_date": analysis.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "weather_desc": str(row.get("weather_desc") or "")[:80],
                         "t": number(row.get("t")), "ws": number(row.get("ws")),
                         "wd": str(row.get("wd") or "")[:8]}
                rows.append((analysis, valid, clean))
            except (KeyError, ValueError, TypeError):
                continue
    if not rows:
        raise ValueError("No usable forecast rows")
    analysis = max(row[0] for row in rows)
    if now - analysis > DAY:
        raise ValueError("Expired analysis")
    slots = {}
    for cycle, valid, row in rows:
        if cycle != analysis:
            continue
        if valid in slots and slots[valid] != row:
            raise ValueError("Conflicting forecast slots")
        slots[valid] = row
    if not any(valid >= now for valid in slots):
        raise ValueError("No future forecast slots")
    return {"schema": SCHEMA, "source": SOURCE,
            "retrieved_at_utc": now.isoformat(),
            "forecast": {"lokasi": {"adm4": LOCATION},
                         "data": [{"cuaca": [[slots[valid] for valid in sorted(slots)]]}]}}

def main(path):
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(SOURCE, headers={"Accept": "application/json",
                                     "User-Agent": "TITAN public weather reference/1.0"})
        with urllib.request.urlopen(req, timeout=15) as response:
            if response.geturl() != SOURCE:
                raise ValueError("Unexpected source redirect")
            payload = json.loads(response.read(2_000_001))
        data = snapshot(payload, dt.datetime.now(UTC))
        print("BMKG Tanggetada snapshot validated")
    except Exception as error:
        print(f"::warning::BMKG Tanggetada snapshot unavailable ({type(error).__name__})")
        data = {"schema": SCHEMA, "source": SOURCE, "status": "unavailable"}
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temporary.replace(target)

if __name__ == "__main__":
    main(sys.argv[1])
