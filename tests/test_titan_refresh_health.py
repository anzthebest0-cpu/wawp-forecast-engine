import json
import io
from datetime import datetime, timedelta, timezone

import pytest

from scripts import titan_refresh_health as health

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)


def manifest(minutes):
    expiry = (NOW+timedelta(minutes=minutes)).isoformat()
    return {"contract": "raw-model-preview-v1", "status": "model_only", "taf_status": health.SAFETY,
            "as_of_utc": (NOW-timedelta(hours=3)).isoformat(), "expires_at_utc": expiry,
            "row_count": 3, "models": {"IFS": {"expires_at_utc": expiry}}}


@pytest.mark.parametrize("minutes,severity,status", [(121,"ok","current"),(120,"warning","approaching_expiry"),(60,"warning","imminent_expiry"),(1,"warning","imminent_expiry"),(0,"critical","expired"),(-1,"critical","expired")])
def test_expiry_boundaries(minutes,severity,status):
    result = health.inspect_manifest(manifest(minutes),NOW)
    assert (result["severity"],result["status"],result["minutes_remaining"]) == (severity,status,minutes)


def test_manifest_fails_closed_on_mismatch_future_or_taf():
    for extra in [{"models": {"IFS": {"expires_at_utc": "2026-12-07T12:30:00Z"}}}, {"taf_status": "issued"}, {"as_of_utc": "2026-12-07T12:03:00Z"}, {"row_count": True}, {"expires_at_utc": None}]:
        assert health.inspect_manifest({**manifest(60),**extra},NOW)["status"] == "invalid_manifest"
    unavailable = {**manifest(60), "status":"unavailable", "row_count":0, "models":{}, "expires_at_utc":None}
    assert health.inspect_manifest(unavailable,NOW)["severity"] == "critical"


def write(path,data):
    path.write_text(json.dumps(data))


def test_successful_refresh_can_have_failed_retention(tmp_path):
    write(tmp_path/"acquisition.json", {"inserted_native_rows":12, "private":"secret"})
    write(tmp_path/"retention-preflight.json", {"stage":"complete","active_managed_verified":True,"active_managed":3,"skipped":[]})
    write(tmp_path/"retention.json", {"stage":"candidate:private-object","active_managed":4,"active_managed_verified":False,"skipped":[{"reason":"secret"}]})
    data = health.make_record(tmp_path,100,2,NOW)
    assert data["preflight"] == {"status":"passed","stage":"complete","active_managed":3}
    assert data["retention"] == {"status":"failed","stage":"candidate","active_managed":None}
    assert health.retention_severity(data) == "critical"
    assert "private" not in json.dumps(data) and "secret" not in json.dumps(data)
    assert health.validated_record(data,100,1) is None
    assert health.validated_record(data,100,2) == data


def test_missing_report_does_not_mean_success(tmp_path):
    data = health.make_record(tmp_path,1,1,NOW)
    assert data["retention"]["status"] == "unknown"
    assert health.retention_severity(data) == "warning"
    write(tmp_path/"acquisition.json", {"inserted_native_rows":0})
    assert health.make_record(tmp_path,1,1,NOW)["retention"]["status"] == "not_required"


def test_backpressure_count_is_critical():
    data = {"preflight":{"status":"passed","active_managed":6}, "retention":{"status":"not_required","active_managed":None}}
    assert health.retention_severity(data) == "critical"


def test_monitor_flags_failed_retention_even_on_green_run(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(health,"urlopen",lambda *args,**kwargs:io.BytesIO(json.dumps(manifest(121)).encode()))
    monkeypatch.setattr(health,"latest_completed",lambda:{"id":1,"run_attempt":1,"conclusion":"success"})
    record={"preflight":{"status":"passed","active_managed":3},"retention":{"status":"failed","active_managed":None}}
    monkeypatch.setattr(health,"download_record",lambda _:record)
    p=tmp_path/"monitor.json"
    assert health.monitor(p,NOW)==1
    data=json.loads(p.read_text())
    assert data["forecast"]["severity"]=="ok" and data["refresh_severity"]=="ok" and data["retention_severity"]=="critical"
    assert "::error::Checkpoint retention" in capsys.readouterr().out


def test_monitor_expired_is_failure_even_when_records_unavailable(tmp_path,monkeypatch):
    monkeypatch.setattr(health,"urlopen",lambda *args,**kwargs:io.BytesIO(json.dumps(manifest(0)).encode()))
    monkeypatch.setattr(health,"latest_completed",lambda:None)
    p=tmp_path/"monitor.json"
    assert health.monitor(p,NOW)==1
    assert json.loads(p.read_text())["forecast"]["status"]=="expired"
