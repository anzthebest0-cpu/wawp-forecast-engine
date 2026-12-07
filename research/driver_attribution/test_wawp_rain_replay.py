"""Research contract tests for profile identity and forward-only fitting."""
import importlib
import unittest
from datetime import datetime, timedelta, timezone

import numpy as np

profiles = importlib.import_module("05_wawp_rain_profiles")
replay = importlib.import_module("06_wawp_rain_replay")


class RainReplayTest(unittest.TestCase):
    def test_profile_features_and_wind_sign(self):
        values = [0, 24, 12, -5, 80, 70, 60, 5, 270, 55]
        payload = {
            "hourly_units": dict(profiles.UNITS),
            "hourly": {name: [value] for name, value in zip(profiles.UNITS, values)},
        }
        ki, pw, rh, u = replay.column_features(payload, 0)
        self.assertGreater(ki, 20)
        self.assertEqual(pw, 55)
        self.assertEqual(rh, 65)
        self.assertAlmostEqual(u, 5)
        self.assertAlmostEqual(replay.eastward_wind(5, 90), -5)
        payload["hourly_units"]["total_column_integrated_water_vapour"] = "undefined"
        self.assertIsNone(replay.column_features(payload, 0)[1])

    def test_profile_rejects_rain_identity_mismatch(self):
        init = datetime(2026, 4, 2, tzinfo=timezone.utc)
        h = [(init + timedelta(hours=j)).strftime("%Y-%m-%dT%H:%M") for j in range(25)]
        fresh = {"latitude": -4.25, "longitude": 121.5, "utc_offset_seconds": 0,
                 "hourly": {"time": h, "precipitation": [0] * 25},
                 "hourly_units": {"precipitation": "mm"}}
        archived = {**fresh, "hourly": {"precipitation": [0] * 25}}
        profiles.validate(fresh, init, archived)
        archived["hourly"]["precipitation"][12] = 0.2
        with self.assertRaisesRegex(ValueError, "precipitation cross-check"):
            profiles.validate(fresh, init, archived)

    def test_outcomes_after_first_evaluation_origin_do_not_fit_first_week(self):
        origin = replay.EVALUATION_START
        rng = np.random.default_rng(123)
        rows = []
        for day in range(-35, 14):
            for hour in (0, 12):
                init = origin + timedelta(days=day, hours=hour)
                for lead in replay.LEADS:
                    valid = init + timedelta(hours=lead)
                    rows.append((init, valid, int(lead == 20), rng.normal(size=len(replay.BASE_COLUMNS)),
                                 rng.normal(size=len(replay.DRIVER_COLUMNS))))
        changed = [(i, v, 1-y if v >= origin else y, b, d) for i, v, y, b, d in rows]
        a = replay.replay(rows)
        b = replay.replay(changed)
        first_week = np.array([origin <= row[0] < origin + timedelta(days=7) for row in rows])
        self.assertTrue(np.isfinite(a[3][first_week]).all())
        np.testing.assert_allclose(a[3][first_week], b[3][first_week])


if __name__ == "__main__":
    unittest.main()
