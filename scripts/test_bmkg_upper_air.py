import unittest
from datetime import datetime,timezone
from fetch_bmkg_upper_air import parse,build,GROUPS
NOW=datetime(2026,12,9,7,tzinfo=timezone.utc)
HTML='<p>Tanggal data: <b>09122026</b></p><select id="other"><option value="ignore.png">ignore</option></select><select id="imageSelect"><option value="SWEAT_Surface_cubic.png">SWEAT</option><option value="../bad.png">bad</option><option value="https://other.test/foo.png">bad</option><option value="a..b.png">bad</option><option value="SWEAT_Surface_cubic.png">duplicate</option></select>'
class UpperAir(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(parse(HTML,NOW),{"date":"09122026","products":["SWEAT_Surface_cubic.png"]})
    def test_stale(self):
        with self.assertRaises(ValueError):parse(HTML.replace("09122026","01122026"),NOW)
    def test_future(self):
        with self.assertRaises(ValueError):parse(HTML.replace("09122026","10122026"),NOW)
    def test_missing_date(self):
        with self.assertRaises(ValueError):parse(HTML.replace("Tanggal data:","Other date:"),NOW)
    def test_partial(self):
        def request(group,timeout):
            if group=="icing":raise OSError("offline")
            return HTML
        report=build(NOW,request)
        self.assertEqual(report["unavailable"],["icing"])
        self.assertEqual(set(report["groups"]),set(GROUPS)-{"icing"})
if __name__=="__main__":unittest.main()
