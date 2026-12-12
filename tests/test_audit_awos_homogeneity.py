import datetime as dt,math,unittest
from scripts.audit_awos_homogeneity import *
class Homogeneity(unittest.TestCase):
    def row(self,h):
        return dict(T=28+2*math.cos(2*math.pi*h/24),Td=22,RH=80,QNH=1010+1.5*math.cos(4*math.pi*h/24),WS=4,WD=90,RA=.2)
    def test_calendar(self):
        self.assertIn(dt.date(2024,8,31),needed_days());self.assertIn(dt.date(2026,11,22),local_days());self.assertNotIn(dt.date(2026,11,23),local_days())
    def test_local_clock_and_harmonic(self):
        a={i:self.row((i/60+8)%24) for i in range(1440)}
        r,p,c=group_day(dt.date(2025,9,1),a,a)
        self.assertEqual(c["T"],1440);self.assertAlmostEqual(r["T_daily_mean"],28)
        self.assertAlmostEqual(math.hypot(r["S2_cos"],r["S2_sin"]),1.5,places=2)
        self.assertAlmostEqual(r["wind_u_kt"],-4);self.assertAlmostEqual(r["wind_v_kt"],0)
        self.assertAlmostEqual(r["rain_snapshot_mean_mm"],.2)
    def test_missing(self):
        a={i:self.row(0) for i in range(120)}
        r,p,c=group_day(dt.date(2025,9,1),{},a)
        self.assertNotIn("T_daily_mean",r);self.assertNotIn("S2_cos",r);self.assertNotIn("rain_snapshot_mean_mm",r)
    def test_calm(self):
        a={i:dict(self.row(0),WS=0,WD=360) for i in range(1440)}
        r,p,c=group_day(dt.date(2025,9,1),a,a)
        self.assertEqual(r["calm_fraction"],1);self.assertEqual(sum(r["wind_sectors"]),0)
    def test_min_group(self):
        self.assertIsNone(stats([1]*9)["mean"]);self.assertEqual(stats([1]*10)["mean"],1)
    def test_seasonal_contrast(self):
        g={f"{y}-{m}_1_22":{"daily":{"T_daily_mean":{"n":20,"mean":v}}} for y,a,b in [(2024,28,29),(2025,28,30),(2026,29,30)] for m,v in [("09",a),("11",b)]}
        self.assertEqual(contrasts(g)["T_daily_mean"]["relocation_year_minus_2024"],1)
        g["2024-09_1_22"]["daily"]["T_daily_mean"]["n"]=14
        self.assertIsNone(contrasts(g)["T_daily_mean"]["relocation_year_minus_2024"])
