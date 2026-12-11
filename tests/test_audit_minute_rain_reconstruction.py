import unittest
from scripts.audit_minute_rain_reconstruction import inspect,features,ticks
class MinuteRainValidationTests(unittest.TestCase):
    def test_delayed_reset_and_first_minute_amount(self):
        a=[3.0]+[0.2]*29+[1.5]*31
        c,inc=inspect(a,1.5,3.)
        self.assertEqual(c["first_minute_drop"],1)
        self.assertEqual(c["corrected_monotonic"],1)
        self.assertEqual(c["legacy_monotonic"],0)
        self.assertEqual(inc[0],2)
        self.assertEqual(len(inc),60)
        self.assertEqual(sum(inc),15)
        self.assertEqual(features(inc)["candidate_15min_bins"],4)
    def test_negative_internal_delta_rejected(self):
        a=[0.]+[1.]*30+[.5]*30
        c,inc=inspect(a,.5,0.)
        self.assertEqual(c["negative_deltas"],1)
        self.assertIsNone(inc)
    def test_missing_minutes_and_invalid_quantization(self):
        a=[0.]*61;a[30]=None
        self.assertEqual(inspect(a,0.,0.)[0]["timestamp_or_ra_gap"],1)
        a[30]=.15
        self.assertEqual(inspect(a,0.,0.)[0]["off_tenth_grid"],1)
        self.assertIsNone(inspect(a,0.,0.)[1])
        self.assertIsNone(ticks(float("nan")))
    def test_hourly_agreement_and_prior_support(self):
        a=[0.]+[1.]*60
        self.assertIsNone(inspect(a,2.,0.)[1])
        c,inc=inspect(a,1.,None)
        self.assertEqual(c["candidate_current_valid"],1)
        self.assertIsNone(inc)
        self.assertIsNone(inspect(a,1.,2.)[1])
    def test_zero_hour_and_first_minute_larger_than_previous(self):
        c,inc=inspect([2.]+[0.]*60,0.,2.)
        self.assertEqual(sum(inc),0)
        self.assertEqual(c["first_minute_drop"],1)
        c,inc=inspect([.1]+[.2]*60,.2,.1)
        self.assertEqual(c["first_minute_drop"],0)
        self.assertEqual(sum(inc),2)
    def test_final_minute_drop_not_ignored(self):
        c,inc=inspect([0.]+[1.]*59+[.5],.5,0.)
        self.assertEqual(c["end_boundary_drop"],1)
        self.assertIsNone(inc)
if __name__=="__main__":unittest.main()
