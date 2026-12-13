import unittest
import numpy as np
from scripts.research_nwp_variable_calibration import *
class Variables(unittest.TestCase):
    def test_wind(self):
        self.assertTrue(np.allclose(vector(10,90),[-10,0]))
        self.assertTrue(np.allclose(vector(0,None),[0,0]))
        self.assertIsNone(vector(10,None))
        self.assertAlmostEqual(float(direction(vector(10,350))),350)
        self.assertEqual(float(angular(350,10)),20)
    def test_rain(self):
        v,m,f=rain_features(np.array([[0.,2.,2.,0.,0.,0.,0.]]))
        self.assertAlmostEqual(v[0],1/6);self.assertAlmostEqual(m[0],1/3)
        self.assertTrue(np.all(np.isfinite(f)))
    def test_interval(self):
        self.assertEqual(interval_score(2,1,3,.2),2)
        self.assertEqual(interval_score(4,1,3,.2),12)
        self.assertEqual(weighted_quantile(np.array([3.,1.,2.]),np.array([.2,.5,.3]),.4),1.)
    def test_past(self):
        rows=[]
        for d in range(80):
            i=datetime(2026,5,1,tzinfo=UTC)+timedelta(days=d)
            for j in range(12):rows.append((i,i+timedelta(hours=12+j),0,None))
        for train,cell,ix,active in slices(rows):
            self.assertLessEqual(max(rows[j][1] for j in np.flatnonzero(train)),rows[ix[0]][0]-timedelta(hours=1))
            self.assertTrue(np.all(~train[ix]))
