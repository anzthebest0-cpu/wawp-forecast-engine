import unittest
from wawp_skewt import profile,td_from_q,LEVELS,LAT,LON,plot
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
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
    def test_compact_render(self):
        rows,point=profile(self.fixture(),{(-4.25,121.5)})
        cycle=datetime(2026,12,9,0,tzinfo=timezone.utc)
        with TemporaryDirectory() as d:
            path=Path(d)/"skewt.png"
            bounds=plot(rows,"gfs",cycle,cycle+timedelta(hours=6),point,path)
            self.assertGreaterEqual(bounds[2],.80)
            self.assertGreaterEqual(bounds[3],.72)
            with Image.open(path) as im:
                self.assertEqual(im.format,"PNG")
                self.assertGreaterEqual(im.width,1000)
                self.assertGreaterEqual(im.height,900)
if __name__=="__main__":unittest.main()
