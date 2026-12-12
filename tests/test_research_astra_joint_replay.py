import unittest,math
from datetime import datetime,timedelta,timezone
from scripts.research_astra_joint_replay import *
class Joint(unittest.TestCase):
    def fixture(self):
        t=datetime(2026,4,1,tzinfo=timezone.utc)
        return [dict(init=t+timedelta(days=d),valid=t+timedelta(days=d,hours=12+j),band="12-24",T=28.,Td=25.,obs_T=26.,obs_Td=24.,rain_mm=2. if d%2 else 0.) for d in range(50) for j in range(12)]
    def test_equivalence_without_bounds(self):
        for t,d,bt,bd in ((27,25,2,-1),(30,24,1,2),(29,29,-2,-1)):
            bdep=bt-bd
            self.assertAlmostEqual(min(t-bt,d-bd),t-bt-max(0,t-d-bdep))
    def test_physical_and_different(self):
        f={"bias":[2.,-1.,3.,.2],"active_local_hour":True}
        z=predict(27.,25.,f)
        self.assertGreater(z["hour30_independent"][1],z["hour30_independent"][0])
        for k in ("hour30_cap","hour30_log_depression"):
            t,d=z[k];self.assertLessEqual(d,t);self.assertTrue(0<rh(t,d)<=100)
        self.assertNotEqual(z["hour30_cap"],z["hour30_log_depression"])
    def test_past_only_and_support(self):
        rows=self.fixture();start=datetime(2026,5,1,tzinfo=timezone.utc)
        x=replay(rows,start);self.assertTrue(x)
        first=x[0]["init"];mut=[dict(r,obs_T=50.,obs_Td=20.) if r["valid"]>first else r for r in rows]
        a=[q["predictions"] for q in x if q["init"]==first];b=[q["predictions"] for q in replay(mut,start) if q["init"]==first]
        self.assertEqual(a,b);self.assertEqual(replay(rows[:20],start),[])
    def test_common_scores(self):
        z=analyze(self.fixture(),datetime(2026,5,1,tzinfo=timezone.utc))["all"]
        self.assertEqual(z["scores"]["hour30_cap"]["Td_above_T"],0)
        self.assertAlmostEqual(z["scores"]["hour30_cap"]["T_mae"],0.)
        self.assertEqual(z["scores"]["hour30_log_depression"]["Td_above_T"],0)
    def test_duplicate(self):
        r=self.fixture()
        with self.assertRaises(ValueError):replay(r+[r[0]],r[0]["init"])
