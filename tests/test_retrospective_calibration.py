from datetime import datetime, timedelta, timezone

import numpy as np

from src.retrospective_calibration import MEMBERS, METHODS, replay, quantile_map, rain_blocks
from src.retrospective_observations import COLUMNS, merge_verified_rows


def test_checkpoint_overlap_and_no_gap_filling():
    start = datetime(2026, 8, 1, tzinfo=timezone.utc)
    row = dict.fromkeys(COLUMNS, 1.0)
    original = {start + timedelta(hours=i): row.copy() for i in range(25) if i != 12}
    recovered = {start + timedelta(hours=i): row.copy() for i in range(-1, 25)}
    combined, provenance = merge_verified_rows(original, recovered)
    assert len(combined) == 25
    assert start + timedelta(hours=12) not in combined
    assert provenance["checkpoint_overlap_hours"] == 24
    recovered[start]["precipitation"] = 2.0
    try:
        merge_verified_rows(original, recovered)
    except ValueError as exc:
        assert "mismatch" in str(exc)
    else:
        raise AssertionError("Conflicting observations must fail")


def synthetic_rows():
    start = datetime(2026, 4, 10, tzinfo=timezone.utc)
    rows = []
    for i in range(38):
        init = start + timedelta(days=i)
        for lead in range(12, 36):
            valid = init + timedelta(hours=lead)
            local_hour = (valid.hour + 8) % 24
            y = 24.0
            x = y + (3.0 if local_hour < 7 else -2.0)
            rows.append((init, valid, y, [x] * len(MEMBERS)))
    return rows


def test_past_only_replay_and_diurnal_bias():
    rows = synthetic_rows()
    scored, _ = replay(rows, "temperature_2m")
    assert scored
    for _, y, preds, _ in scored:
        assert np.allclose(preds[METHODS.index("hour30")], y)
    future = datetime(2026, 5, 15, tzinfo=timezone.utc)
    changed = [(i, v, 40.0 if v >= future else y, x) for i, v, y, x in rows]
    second, _ = replay(changed, "temperature_2m")
    # The first forecast initialization cannot see outcomes from its own day onward.
    assert np.allclose(scored[0][2], second[0][2])


def test_quantile_map_degenerate_forecast():
    result = quantile_map(np.full((100, 1), 25.0), np.full(100, 20.0), np.array([[25.0], [26.0]]))
    assert np.allclose(result[:, 0], [20.0, 21.0])


def test_blocks_never_bridge_missing_hours_or_cycles():
    init = datetime(2026, 4, 10, tzinfo=timezone.utc)
    rows = [(init, init + timedelta(hours=h), 1.0, [2.0] * len(MEMBERS)) for h in (13, 14, 15, 17, 18)]
    blocks = rain_blocks(rows, 3)
    assert len(blocks) == 1 and blocks[0][0].hour == 15
    assert blocks[0][1] == 3 and np.allclose(blocks[0][2], 6)
