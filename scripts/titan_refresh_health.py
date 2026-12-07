"""Counts/status only. No provider acquisition, archive mutation or TAF generation."""
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

REPO = "anzthebest0-cpu/wawp-forecast-engine"
MANIFEST = "https://anzthebest0-cpu.github.io/wawp-forecast-engine/data/model_preview_manifest.json"
WORKFLOW = "wawp_model_only_refresh.yml"
SAFETY = "withheld_pending_independent_validation"
STAGES = {"preflight", "latest_readback", "registration", "inventory_reconciliation", "rollback_readback", "candidate", "complete"}
RETENTION_STATES = {"passed", "failed", "not_required", "unknown"}


def utc(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.utcoffset() is not None else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def count(value):
    return value if type(value) is int and 0 <= value <= 2**53-1 else None


def inspect_manifest(m, now):
    """Same absolute expiry contract as the watchdog, never extrapolate freshness."""
    bad = {"severity": "critical", "status": "invalid_manifest", "minutes_remaining": None}
    if not isinstance(m, dict) or m.get("contract") != "raw-model-preview-v1" or m.get("taf_status") != SAFETY:
        return bad
    models, rows = m.get("models"), count(m.get("row_count"))
    as_of = utc(m.get("as_of_utc"))
    if not isinstance(models, dict) or rows is None or not as_of or as_of > now + timedelta(minutes=2):
        return bad
    if m.get("status") == "unavailable" and not models and rows == 0 and m.get("expires_at_utc") is None:
        return {"severity": "critical", "status": "unavailable", "minutes_remaining": None, "models": 0}
    expiry = utc(m.get("expires_at_utc"))
    expiries = [utc(v.get("expires_at_utc")) if isinstance(v, dict) else None for v in models.values()]
    if m.get("status") != "model_only" or not models or not rows or not expiry or not as_of < expiry <= as_of + timedelta(hours=6, minutes=1) or any(v is None for v in expiries) or expiry != min(expiries):
        return bad
    left = math.floor((expiry-now).total_seconds()/60)
    return {"severity": "critical" if expiry <= now else "warning" if left <= 120 else "ok",
            "status": "expired" if expiry <= now else "imminent_expiry" if left <= 60 else "approaching_expiry" if left <= 120 else "current",
            "minutes_remaining": left, "models": len(models), "expires_at_utc": expiry.isoformat()}


def read_json(path):
    try:
        if path.stat().st_size > 1_000_000:
            return {}
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeError, ValueError):
        return {}


def retention_summary(report, required=True):
    stage = report.get("stage", "unknown")
    stage = stage.split(":", 1)[0] if isinstance(stage, str) else "unknown"
    stage = stage if stage in STAGES else "unknown"
    verified = stage == "complete" and report.get("active_managed_verified") is True and report.get("skipped") == [] and count(report.get("active_managed")) is not None
    status = "passed" if verified else "failed" if report else "unknown" if required else "not_required"
    return {"status": status, "stage": stage, "active_managed": count(report.get("active_managed")) if verified else None}


def make_record(directory, run, attempt, now):
    inserted = count(read_json(directory / "acquisition.json").get("inserted_native_rows"))
    return {"schema": 1, "run": run, "attempt": attempt, "as_of_utc": now.isoformat(), "inserted_native_rows": inserted,
            "preflight": retention_summary(read_json(directory / "retention-preflight.json")),
            "retention": retention_summary(read_json(directory / "retention.json"), required=inserted != 0)}


def validated_record(data, run, attempt):
    if data.get("schema") != 1 or data.get("run") != run or data.get("attempt") != attempt or not utc(data.get("as_of_utc")):
        return None
    def phase(key):
        v = data.get(key)
        if not isinstance(v, dict) or v.get("status") not in RETENTION_STATES or v.get("stage") not in STAGES | {"unknown"}:
            raise ValueError("Invalid health phase")
        return {"status": v["status"], "stage": v["stage"], "active_managed": count(v.get("active_managed")) if v["status"] == "passed" else None}
    try:
        return {"schema": 1, "run": run, "attempt": attempt, "as_of_utc": utc(data["as_of_utc"]).isoformat(), "inserted_native_rows": count(data.get("inserted_native_rows")), "preflight": phase("preflight"), "retention": phase("retention")}
    except (ValueError, TypeError):
        return None


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", "repos/"+REPO+"/"+path], text=True, stderr=subprocess.DEVNULL, timeout=30))


def latest_completed():
    rows = api(f"actions/workflows/{WORKFLOW}/runs?branch=main&status=completed&per_page=1")["workflow_runs"]
    return rows[0] if rows else None


def download_record(row):
    if not row:
        return None
    run, attempt = count(row.get("id")), count(row.get("run_attempt"))
    if not run or not attempt:
        return None
    try:
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["gh", "run", "download", str(run), "--repo", REPO, "--name", f"model-refresh-health-{run}-{attempt}", "--dir", td], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
            return validated_record(read_json(Path(td)/"refresh-health.json"), run, attempt)
    except (OSError, subprocess.SubprocessError):
        return None


def retention_severity(record):
    if not record:
        return "warning"
    phases = [record["preflight"], record["retention"]]
    if any(p["status"] == "failed" or (p["active_managed"] or 0) >= 6 for p in phases):
        return "critical"
    return "warning" if any(p["status"] == "unknown" for p in phases) else "ok"


def emit(severity, message):
    if severity == "critical":
        print("::error::"+message)
    elif severity == "warning":
        print("::warning::"+message)
    else:
        print(message)


def monitor(path, now):
    try:
        # Cache-busting is read-only; no tokens are sent to the public endpoint.
        req = Request(MANIFEST+"?monitor="+str(int(now.timestamp()//60)), headers={"Cache-Control": "no-cache", "User-Agent": "TITAN-reliability-monitor"})
        with urlopen(req, timeout=20) as response:
            body = response.read(1_000_001)
        m = inspect_manifest(json.loads(body), now) if len(body) <= 1_000_000 else inspect_manifest(None, now)
    except (OSError, URLError, ValueError):
        m = {"severity": "critical", "status": "manifest_unreadable", "minutes_remaining": None}
    record = None
    row = None
    try:
        row = latest_completed()
        record = download_record(row)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        pass
    retention = retention_severity(record)
    # A failed collection is actionable even when an older preview remains current.
    refresh = "critical" if row and row.get("conclusion") in {"failure", "timed_out", "action_required"} else "ok" if row and row.get("conclusion") == "success" else "warning"
    out = {"schema": 1, "as_of_utc": now.isoformat(), "forecast": m, "refresh_run": count(row.get("id")) if row else None, "refresh_severity": refresh, "retention_severity": retention, "refresh_health": record}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2, allow_nan=False)+"\n")
    emit(m["severity"], f"Point preview: {m['status']}; minutes remaining: {m['minutes_remaining']}")
    emit(refresh, f"Latest completed refresh run: {out['refresh_run']}; status: {refresh}")
    emit(retention, f"Checkpoint retention: {retention}; inspect run {out['refresh_run']} health artifact and diagnostic logs")
    return 1 if "critical" in {m["severity"], retention, refresh} else 0


def main():
    now = datetime.now(timezone.utc)
    if sys.argv[1] == "record":
        directory, path = Path(sys.argv[2]), Path(sys.argv[3])
        data = make_record(directory, int(os.environ["GITHUB_RUN_ID"]), int(os.environ["GITHUB_RUN_ATTEMPT"]), now)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
        severity = retention_severity(data)
        emit("warning" if severity == "critical" else severity, "Checkpoint health: preflight="+data["preflight"]["status"]+"; post-collection="+data["retention"]["status"])
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
                f.write(f"\n### Checkpoint retention\nPreflight: {data['preflight']['status']} · Post-collection: {data['retention']['status']} · New native rows: {data['inserted_native_rows']}\n")
    elif sys.argv[1] == "monitor":
        sys.exit(monitor(Path(sys.argv[2]), now))
    else:
        raise SystemExit("Unknown mode")


if __name__ == "__main__":
    main()
