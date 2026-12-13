import unittest
from scripts.research_nwp_followup import *
class Followup(unittest.TestCase):
    def test_fallback_pool(self):
        init=2000000000//3600*3600
        hist=[(init-1000000,init-j*3600,float(j)) for j in range(1,24*18)]
        a,b,mode=select_residuals(hist,init,0)
        self.assertGreaterEqual(len(a),100);self.assertEqual(mode,"global_fallback");self.assertEqual(a,b)
        near=[z for z in a if abs((((z[1]+28800)//3600)%24+12)%24-12)<=2]
        self.assertLess(len(near),100)
    def test_duplicate_future(self):
        init=2000000000//3600*3600
        hist=[(init-1000000,init-j*3600,1.) for j in range(1,24*30)]
        hist.extend([(init,init-3600,999.),(init-7200,init-3600,2.),(init-7200,init+3600,999.)])
        a,b,mode=select_residuals(hist,init,0)
        self.assertEqual(len(a),719);self.assertEqual(max(z[2] for z in a),2.)
        self.assertNotIn(999.,[z[2] for z in a])
    def test_raw_fallback(self):
        from datetime import datetime,timezone
        i=datetime(2026,7,1,tzinfo=timezone.utc);rows=[(i,i+timedelta(hours=12),2.,np.array([2.]))]
        p,d=rain_policy(rows,np.array([1.]))
        self.assertEqual(d["raw_fallback_pairs"],1);self.assertEqual(p[0][3]["expanding_mos_or_raw"],1.)
    def test_event_support(self):
        self.assertFalse(event_support(np.ones(200,bool),np.ones(200,bool),np.arange(200)))
