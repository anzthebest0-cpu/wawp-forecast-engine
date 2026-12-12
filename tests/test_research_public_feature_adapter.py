import unittest
from scripts.research_public_feature_adapter import *
from scripts.research_integrated_features import fixture_provider
class PublicAdapter(unittest.TestCase):
    def test_date_gate(self):
        fixed(DATES[0])
        with self.assertRaises(ValueError):fixed("20261123")
    def test_ranges(self):
        rows=[(i*1000,v[0],v[1],"6 hour fcst") for i,v in enumerate(FIELDS.values())]+[(9000,"OTHER","surface","6 hour fcst")]
        self.assertEqual(ranges(rows)["ps"],(0,999))
        with self.assertRaises(ValueError):ranges(rows[:-2])
        with self.assertRaises(ValueError):ranges(rows+[rows[0]])
    def test_omega_units(self):
        self.assertEqual(normalize_unit("omega700","Pa s**-1"),"Pa/s")
        with self.assertRaises(ValueError):normalize_unit("omega700","m s**-1")
    def test_public_kernel_gate(self):
        a=fixture_provider({},"event")["gfs"];b=fixture_provider({},"control")["gfs"]
        with self.assertRaises(ValueError):public_gfs_pair(a,b)
        a.update(public_reference=DATES[0],synthetic=False);b.update(public_reference=DATES[1],synthetic=False)
        with self.assertRaises(ValueError):coastal_features(a,b,ARP)
        out=public_gfs_pair(a,b)
        self.assertAlmostEqual(out["q700_coastal_gkg"]["reference_oct"]-out["q700_coastal_gkg"]["reference_apr"],.5)
    def test_prior_rejected(self):
        with self.assertRaises(ValueError):read_prior({"status":"incomplete"})
        with self.assertRaises(ValueError):validate_sat_row({},DATES[0],"0730")
