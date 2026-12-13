import unittest
from scripts.research_nwp_overlap_audit import inventory,summarize,UTC,dt
class Audit(unittest.TestCase):
    def test_inventory(self):
        x=inventory([{"Name":"000HLY.202101.dat","Size":100},{"Name":"000HLY.202612.dat","Size":100},{"Name":"000OneMinute.20250101.dat","Size":100}],"drive")
        self.assertEqual(list(x),["202101"])
    def test_six_hour(self):
        t=dt.datetime(2025,1,1,tzinfo=UTC);obs={t+dt.timedelta(hours=j):{"precipitation":.2} for j in range(-5,24)}
        x=summarize(obs,"202501")
        self.assertEqual(x["valid_rain_hours"],24);self.assertEqual(x["complete_six_hour_ends"],4);self.assertEqual(x["wet_six_hour_ends_ge1"],4)
        self.assertFalse(x["coverage_screen_pass"])
