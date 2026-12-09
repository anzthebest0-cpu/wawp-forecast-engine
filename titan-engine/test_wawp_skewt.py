import unittest
from wawp_skewt import profile,td_from_q,LEVELS,LAT,LON
class Profiles(unittest.TestCase):
    def fixture(self):
        fields={("sp",0):98000,("2t",0):300,("2d",0):296}
        for p in LEVELS:
            fields["t",p]=220+80*p/1000
            fields["q",p]=.00005+.012*(p/1000)**4
        return fields
    def test_mask_and_native_levels(self):
        rows,point=profile(self.fixture(),{(-4.25,121.5)})
        self.assertEqual(rows[0]["p_hpa"],980)
        self.assertEqual(rows[1]["p_hpa"],925)
        self.assertEqual(rows[-1]["p_hpa"],100)
        self.assertTrue(all(x["td_c"] is None or x["td_c"]<=x["t_c"] for x in rows))
    def test_missing_level(self):
        fields=self.fixture();del fields["q",700]
        with self.assertRaisesRegex(ValueError,"core level"):profile(fields,{(-4.25,121.5)})
    def test_grid_mismatch(self):
        with self.assertRaisesRegex(ValueError,"grid point"):profile(self.fixture(),{(-4.25,121.5),(-4.5,121.5)})
    def test_supersaturation(self):
        fields=self.fixture();fields["2d",0]=310
        with self.assertRaisesRegex(ValueError,"Surface dewpoint"):profile(fields,{(-4.25,121.5)})
    def test_zero_humidity_missing(self):
        self.assertIsNone(td_from_q(0,100))
if __name__=="__main__":unittest.main()
