import unittest,datetime as dt,copy
from scripts.research_historical_extraction import *
class Extraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=artificial_frames("event");cls.c=artificial_frames("control")
    def test_regime_boundaries(self):
        self.assertEqual(regime(dt.datetime(2025,9,30,15,59)),"pre_obstructed")
        self.assertEqual(regime(dt.datetime(2025,9,30,16)),"transition_uncertain")
        self.assertEqual(regime(dt.datetime(2025,10,31,16)),"post_improved_reported")
        self.assertEqual(window_regime(dt.datetime(2025,10,31,17)),"transition_uncertain")
        self.assertEqual(pair_regime(dt.datetime(2025,9,1,6),dt.datetime(2025,11,1,6)),"mixed_or_transition")
    def test_plan(self):
        m,s=fixture();p=build_plan(s)
        self.assertEqual(len(p),6)
        self.assertEqual(sum(len(x[r]["satellite"]) for x in p for r in ("event","control")),228)
        self.assertEqual(cycle(dt.datetime(2025,1,1,0)),(dt.datetime(2024,12,31,18),6))
        self.assertEqual(cycle(dt.datetime(2025,1,1,5)),(dt.datetime(2024,12,31,18),11))
        with self.assertRaises(ValueError):build_plan(s[:5])
    def test_budget(self):
        b=Budget(100);b.reserve(60);b.receive(60,20)
        with self.assertRaises(ValueError):b.reserve(41)
        b.reserve(40);b.receive(40,40)
        self.assertEqual(b.reserved,100);self.assertEqual(b.received,60)
    def test_trajectory(self):
        h1,h2,traj,fail=satellite_features(self.e,self.c)
        self.assertEqual(len(traj),19);self.assertEqual(sum(v["predictor_eligible"] for v in traj.values()),10)
        self.assertFalse(traj[-20]["predictor_eligible"]);self.assertFalse(traj[60]["predictor_eligible"])
        self.assertAlmostEqual(h1["event"]-h1["control"],-5)
        self.assertAlmostEqual(h2["event"]-h2["control"],-2)
        self.assertEqual(fail,{})
    def test_missing_no_replacement(self):
        e=dict(self.e);del e[-90]
        h1,h2,traj,fail=satellite_features(e,self.c)
        self.assertIsNone(h1["reason"]);self.assertEqual(h2["reason"],"missing_frame")
        self.assertEqual(len(traj),19);self.assertEqual(fail,{"missing_frame":1})
    def test_timing_and_real_rejection(self):
        e=dict(self.e);e[-30]=dict(e[-30],scan_end_offset=1)
        self.assertEqual(satellite_features(e,self.c)[0]["reason"],"timing_failed")
        e[-30]=dict(self.e[-30],synthetic=False)
        with self.assertRaises(ValueError):satellite_features(e,self.c)
    def test_vpd_without_pressure(self):
        t=dt.datetime(2025,1,1,0);v=local_features(t,artificial_local(t,"event"))
        self.assertEqual(set(v),set(LOCAL_FIELDS));self.assertIsNotNone(v["vpd_hPa_post30"])
        self.assertNotIn("thetae_K_post30",v)
        self.assertIsNone(local_features(t,{})["T_post30"])
    def test_synthetic_manifest_reject_before_provider(self):
        m,s=fixture();bad=copy.deepcopy(m);bad["minute_sources"].append(["bad"])
        with self.assertRaises(ValueError):execute_synthetic(bad,s)
        with self.assertRaises(ValueError):execute_synthetic(m,list(reversed(s)))
        with self.assertRaises(ValueError):authorized_real_plan(m,{},m["minute_sources"],s)
