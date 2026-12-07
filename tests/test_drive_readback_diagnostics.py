import json
from pathlib import Path

import pytest
import requests

from src import rolling_checkpoint_transport as transport


def response(status, reasons=(), *, data=None):
    r = requests.Response()
    r.status_code = status
    r._content = data if data is not None else json.dumps({"error": {"message": "private-response-body", "errors": [{"reason": x} for x in reasons]}}).encode()
    r._content_consumed = True
    return r


def fixture(monkeypatch, responses):
    t = object.__new__(transport.RollingTransport)
    t.kind = "drive"
    monkeypatch.setattr(t, "_headers", lambda: {"Authorization": "Bearer private-token"})
    monkeypatch.setattr(transport.time, "sleep", lambda _: None)
    calls = []
    def get(*args, **kwargs):
        calls.append(kwargs)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(transport.requests, "get", get)
    return t, calls


@pytest.mark.parametrize("reason", ["insufficientFilePermissions", "forbidden", "private-unknown", "dailyLimitExceeded"])
def test_non_throttling_403_stops_and_redacts(monkeypatch, capsys, reason):
    t, calls = fixture(monkeypatch, [response(403, [reason])])
    with pytest.raises(transport.DriveReadbackError) as exc:
        t._get({"id": "private-object"}, {})
    d = exc.value.diagnostic
    assert d["http_status"] == 403 and d["operation"] == "metadata" and d["attempt"] == 1 and not d["retrying"]
    assert d["reason"] == (reason if reason in transport.DRIVE_REASONS else "unknown")
    assert len(calls) == 1
    output = capsys.readouterr().out + str(exc.value)
    assert all(x not in output for x in ("private-object", "private-token", "private-response-body", "private-unknown"))


def test_explicit_throttle_and_server_error_retry(monkeypatch, tmp_path):
    t, calls = fixture(monkeypatch, [response(403, ["userRateLimitExceeded"]), response(503), response(200, data=b"abc")])
    p = tmp_path / "payload"
    t._get({"id": "id", "size": 3}, {"alt": "media"}, p)
    assert p.read_bytes() == b"abc" and len(calls) == 3
    assert all(c["allow_redirects"] is False for c in calls)


def test_mixed_or_malformed_reason_never_retries_403(monkeypatch):
    for r in [response(403, ["rateLimitExceeded", "forbidden"]), response(403, data=b"not-json"), response(403, data=b"x"*20000)]:
        t, calls = fixture(monkeypatch, [r])
        with pytest.raises(transport.DriveReadbackError) as exc:
            t._get({"id": "id"}, {})
        assert exc.value.diagnostic["reason"] == "unknown" and len(calls) == 1


def test_bounded_retry_failure(monkeypatch, tmp_path):
    t, calls = fixture(monkeypatch, [response(429)]*4)
    with pytest.raises(transport.DriveReadbackError) as exc:
        t._get({"id": "id", "size": 1}, {"alt": "media"}, tmp_path/"payload")
    assert len(calls) == 4 and exc.value.diagnostic["operation"] == "media" and exc.value.diagnostic["attempt"] == 4


def test_unauthenticated_read_may_refresh_once(monkeypatch):
    t, calls = fixture(monkeypatch, [response(401), response(401)])
    refresh = []
    monkeypatch.setattr(t, "inventory", lambda: refresh.append(True))
    with pytest.raises(transport.DriveReadbackError):
        t._get({"id": "id"}, {})
    assert len(calls) == 2 and refresh == [True]
