import datetime as dt,math,unittest
from scripts.research_pressure_tides import basis,fit_daily,fit_reference,expected_change,describe,evaluate

class PressureTideTests(unittest.TestCase):
    def test_recover_known_harmonics_with_intercept(self):
        b=[.4,-.3,1.1,.8]
        for offset in (1000.,1015.):
            rows=[(m,offset+sum(x*y for x,y in zip(b,basis(m)))) for m in range(0,1440,60)]
            fit=fit_daily(rows)
            for x,y in zip(b,fit):self.assertAlmostEqual(x,y,places=9)
        self.assertAlmostEqual(describe(b)["S1_amplitude_hPa"],.5)
    def test_missing_sector_withheld(self):
        self.assertIsNone(fit_daily([(m,1000.) for m in range(0,1080,60)]))
    def test_reference_minimum_and_header(self):
        day=dt.date(2025,1,1)
        daily=[(day+dt.timedelta(days=i),"A",[1.,0.,0.,0.]) for i in range(20)]
        r=fit_reference(daily)
        self.assertIn(("A",1),r)
        self.assertNotIn(("B",1),r)
        self.assertFalse(fit_reference(daily[:19]))
    def test_change_across_midnight(self):
        b=[.4,-.3,1.1,.8]
        self.assertAlmostEqual(expected_change(b,0,60),expected_change(b,1440,60))
        self.assertAlmostEqual(expected_change(b,60,60),-expected_change(b,0,-60))
    def test_exact_clock_matching_rank_invariance(self):
        daily=[(dt.date(2025,1,i),"A",[.5,.3,1.,.2]) for i in range(1,21)]
        issues=[("hourly_ge1.5","legacy","A",dt.date(2026,1,i),480,0,60,0,float(i)/10) for i in range(1,7)]
        issues.append(("hourly_ge1.5","legacy","A",dt.date(2026,1,7),480,0,60,1,.7))
        v=evaluate(daily,issues,"same_header",[2025],[2026])
        x=v["matched"]["hourly_ge1.5|legacy|2026|0|60"]
        self.assertEqual(x["events"],1)
        self.assertAlmostEqual(x["raw_conditional_rank"],x["residual_conditional_rank"])
        self.assertAlmostEqual(x["median_raw_minus_matched_hPa"],x["median_residual_minus_matched_hPa"])
        self.assertEqual(v["dry_control_rmse"]["2026|60"]["n"],6)
if __name__=="__main__":unittest.main()
