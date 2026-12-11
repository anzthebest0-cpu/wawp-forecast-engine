import datetime as dt
import unittest
from scripts.audit_observation_semantics import rain_interval,solar_summary,tick
class SemanticsTests(unittest.TestCase):
    def test_hour_end_and_prior_end_differ(self):
        t=dt.datetime(2026,1,1,0)
        data={t+dt.timedelta(minutes=i):0. for i in range(-60,1)}
        data[t-dt.timedelta(minutes=1)]=1.2
        data[t]=1.5
        r=rain_interval(data,t)
        self.assertEqual(r["boundary_t"],15)
        self.assertEqual(r["boundary_t_minus_1"],12)
        self.assertEqual(r["sum_last_60"],27)
        self.assertEqual(r["sum_previous_60"],12)
        self.assertTrue(r["nondecreasing_within_hour"])
    def test_gap_never_interpolated(self):
        t=dt.datetime(2026,1,1)
        data={t+dt.timedelta(minutes=i):0. for i in range(-60,1)}
        del data[t-dt.timedelta(minutes=60)]
        self.assertIsNone(rain_interval(data,t))
    def test_clock_reset_and_mid_hour_decrease(self):
        t=dt.datetime(2026,1,1)
        data={t+dt.timedelta(minutes=i):1. for i in range(-60,1)}
        data[t]=0.
        r=rain_interval(data,t)
        self.assertTrue(r["boundary_drop"])
        self.assertTrue(r["nondecreasing_within_hour"])
        data[t-dt.timedelta(minutes=10)]=0.5
        self.assertFalse(rain_interval(data,t)["nondecreasing_within_hour"])
    def test_solar_clock_and_insufficient_support(self):
        sums=[0.]*24
        sums[4]=10000
        r=solar_summary(sums,[100]*24)
        self.assertEqual(r["peak_file_hour"],4)
        self.assertEqual(r["peak_if_utc_wita"],12)
        self.assertEqual(solar_summary(sums,[0]*24)["status"],"insufficient_hour_support")
    def test_qnh_quantization(self):
        self.assertEqual(tick(1011.3),10113)
        self.assertEqual(tick(1011.4)-tick(1011.3),1)
if __name__=="__main__":unittest.main()
