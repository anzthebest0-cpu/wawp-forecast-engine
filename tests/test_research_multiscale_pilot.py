import datetime as dt,unittest
from scripts.research_multiscale_pilot import cycle,pick,OFFSETS
class Pilot(unittest.TestCase):
    def test_clock(self):
        for h in range(24):
            t=dt.datetime(2025,1,1,h);c,l=cycle(t)
            self.assertIn(c.hour,(0,6,12,18));self.assertTrue(6<=l<=11);self.assertEqual(t-c,dt.timedelta(hours=l))
    def test_offsets(self):
        self.assertEqual(len(OFFSETS),19);self.assertEqual((OFFSETS[0],OFFSETS[-1]),(-120,60))
    def test_pick(self):
        rows=[{"pair":{"year":y,"month":m,"provenance":p}} for y,p in ((2025,"checkpoint_legacy"),(2026,"checkpoint_legacy"),(2026,"original_hourly")) for m in range(1,5)]
        a=pick(rows);self.assertEqual(len(a),6);self.assertEqual(a,pick(list(reversed(rows))))
