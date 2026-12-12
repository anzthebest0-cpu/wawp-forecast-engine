import unittest,datetime as dt
from unittest.mock import patch
from scripts.research_native_retrieval import *
from scripts.research_historical_extraction import artificial_frames
class Native(unittest.TestCase):
    def test_gate(self):
        public_anchor(ANCHORS[0])
        with self.assertRaises(ValueError):native_gfs(dt.datetime(2026,1,1,7),Budget(1000))
    def test_reservation(self):
        b=Budget(100)
        with patch("scripts.research_native_retrieval.request",side_effect=OSError):
            with self.assertRaises(OSError):fetch(b,"public",50)
        self.assertEqual(b.reserved,51);self.assertEqual(b.received,0)
        with self.assertRaises(ValueError):fetch(b,"public",49)
    def test_offsets(self):
        x=list(offsets(ARP));self.assertEqual(len(x),32)
        for r,az,(lat,lon) in x:
            self.assertAlmostEqual(GEOD.inv(ARP[1],ARP[0],lon,lat)[2],r,places=5)
    def test_trajectory_contract(self):
        a=artificial_frames("event");b=artificial_frames("control")
        with self.assertRaises(ValueError):native_satellite_features(a,b)
        for f in (a,b):
            for v in f.values():v["public_reference"]=True
        h1,h2,traj,fail=native_satellite_features(a,b)
        self.assertEqual(len(traj),19);self.assertEqual(sum(v["predictor_eligible"] for v in traj.values()),10)
        self.assertAlmostEqual(h2["event"]-h2["control"],-2)
        del a[-90]
        self.assertEqual(native_satellite_features(a,b)[1]["reason"],"missing_frame")
