from datetime import datetime, timedelta, timezone

from src.retrospective_verification import (
    forecast_value, observation_at, season, summarize, MIN_PAIRS,
)


def cases(obs, forecast):
    start = datetime(2026, 8, 1, tzinfo=timezone.utc)
    return [(start + timedelta(hours=12 * i), obs, [forecast]) for i in range(MIN_PAIRS)]


def test_missing_support_is_distinct_from_zero_bias():
    assert summarize([], ["GFS_GLOBAL"], "temperature_2m") == {
        "n": 0, "days": 0, "valid_hours": 0, "scores": {}
    }
    score = summarize(cases(25, 25), ["GFS_GLOBAL"], "temperature_2m")
    assert score["n"] == MIN_PAIRS
    assert score["scores"]["GFS_GLOBAL"]["bias"] == 0
    assert score["scores"]["GFS_GLOBAL"]["bias_ci95"] is None


def test_direction_wrap_and_calm_mask():
    score = summarize(cases(350, 10), ["GFS_GLOBAL"], "wind_direction_10m")
    assert score["scores"]["GFS_GLOBAL"]["bias"] == 20
    assert score["scores"]["GFS_GLOBAL"]["mae"] == 20
    t = datetime(2026, 8, 1, tzinfo=timezone.utc)
    assert observation_at({t: {"wind_speed_10m": 0, "wind_direction_10m": 180}}, t, "wind_direction_10m") is None


def test_hourly_rain_and_units():
    data = {"hourly_units": {"precipitation": "mm"}, "hourly": {"precipitation": [0, 1, 2]}}
    assert forecast_value(data, 2, "precipitation") == 2
    assert forecast_value(data, 3, "precipitation") is None
    data["hourly_units"]["precipitation"] = "inch"
    assert forecast_value(data, 2, "precipitation") is None
    score = summarize(cases(0, 0), ["GFS_GLOBAL"], "precipitation")["scores"]["GFS_GLOBAL"]
    assert score["bias"] == 0 and score["wet_days"] == 0 and score["csi"] is None


def test_season_uses_wita_date():
    assert season(datetime(2026, 10, 31, 16, tzinfo=timezone.utc)) == "wet"
    assert season(datetime(2026, 10, 31, 15, tzinfo=timezone.utc)) == "dry"
