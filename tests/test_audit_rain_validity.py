import datetime as dt,unittest
from scripts.audit_rain_validity import compare,summarize
class Rain(unittest.TestCase):
    def test_overlap(self):
        a=dt.datetime(2025,1,1);b=a+dt.timedelta(hours=1);c=b+dt.timedelta(hours=1);d=c+dt.timedelta(hours=1)
        x=compare({a:0,b:1.5,c:None,d:3},{a:0,b:1.4,c:None})
        self.assertEqual(x["overlap_timestamps"],3);self.assertEqual(x["exact_numeric_matches"],1)
        self.assertEqual(x["threshold_1_5_disagreement"],1);self.assertEqual(x["original_timestamp_only"],1)
    def test_no_overlap(self):self.assertEqual(compare({},{}),{})
    def test_denominator(self):
        self.assertEqual(summarize({"labelled_hours":2,"unavailable_minutes":60,"hours_with_unavailable_minutes":1})["unavailable_minute_fraction"],.5)
        self.assertIsNone(summarize({})["any_unavailable_minute_fraction"])
