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
        self.assertAlmostEqual(r["S2_cos"],1.5,places=9)
        self.assertAlmostEqual(r["S2_sin"],0,places=9)
        self.assertAlmostEqual(r["S1_cos"],0,places=9)
        self.assertAlmostEqual(r["S1_sin"],0,places=9)
        self.assertAlmostEqual(r["wind_u_kt"],-4);self.assertAlmostEqual(r["wind_v_kt"],0)
        self.assertAlmostEqual(r["rain_snapshot_mean_mm"],.2)
    def test_harmonic_amplitude_phase_uneven_coverage(self):
        h=np.arange(1440)/60
        y=(1011+.7*np.cos(2*np.pi*(h-5.25)/24)+1.4*np.cos(4*np.pi*(h-9.5)/24)).reshape(24,60)
        # Unequal missing minutes by hour, all 24 hours still supported.
        for hour in range(24):
            y[hour,:hour%9]=np.nan
        c=pressure_harmonics(y)
        for n,amp,phase in ((1,.7,5.25),(2,1.4,9.5)):
            self.assertAlmostEqual(c[f"S{n}_cos"],amp*math.cos(2*math.pi*n*phase/24),places=9)
            self.assertAlmostEqual(c[f"S{n}_sin"],amp*math.sin(2*math.pi*n*phase/24),places=9)
        rec=aggregate([(c,{},dict(QNH=int(np.isfinite(y).sum())))]*10,10)
        self.assertAlmostEqual(rec["harmonics"]["S1"]["first_peak_local_hour"],5.25,places=9)
        self.assertAlmostEqual(rec["harmonics"]["S2"]["first_peak_local_hour"],9.5,places=9)
    def test_harmonic_coverage_boundaries(self):
        y=np.full((24,60),1010.)
        y[:,:5]=np.nan
        self.assertTrue(pressure_harmonics(y)) # exactly 1320
        y[0,5]=np.nan
        self.assertEqual(pressure_harmonics(y),{})
        y=np.full((24,60),1010.)
        y[3,:16]=np.nan
        self.assertEqual(pressure_harmonics(y),{}) # inadequate hour despite total support
        y[3,15]=1010.
        self.assertTrue(pressure_harmonics(y)) # exactly 45 in weakest hour
    def test_wita_midnight_distinct_utc_days(self):
        a={i:dict(self.row(0),T=26,QNH=1009) for i in range(1440)}
        b={i:dict(self.row(0),T=29,QNH=1012) for i in range(1440)}
        r,p,c=group_day(dt.date(2025,9,1),a,b)
        self.assertEqual(p["T"],[26.]*8+[29.]*16)
        self.assertAlmostEqual(r["T_daily_mean"],28)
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
