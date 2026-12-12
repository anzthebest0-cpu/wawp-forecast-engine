import unittest
import numpy as np
from scripts.research_satellite_method import radiance,invert,weighted_quantile,geometry,coverage_margin,metrics
class TestMethods(unittest.TestCase):
    def test_quantile(self):
        self.assertEqual(weighted_quantile([1,2,3],[1,8,1],.5),2)
        self.assertEqual(weighted_quantile([3,1,2],[1,1,8],.1),1)
    def test_invalid_weight(self):
        with self.assertRaises(ValueError):weighted_quantile([1,2],[0,1],.5)
    def test_count_flags(self):
        r,ok=radiance([0,1,65534,65535,np.nan],dict(error_count=65534,space_count=65535,bits=14,gain=.1,offset=-1))
        self.assertEqual(ok.tolist(),[True,True,False,False,False]);self.assertLess(r[0],0)
    def test_planck(self):
        c,h,k,w=299792458.,6.62607015e-34,1.380649e-23,10.4e-6
        cal=dict(c=c,h=h,k=k,wave=w,c0=0,c1=1,c2=0)
        rad=2*h*c*c/(w**5*np.expm1(h*c/(k*w*250)))/1e6
        self.assertAlmostEqual(invert([rad],cal)[0],250,places=9)
        with self.assertRaises(ValueError):invert([0],cal)
    def test_parallax(self):
        station=(-4.344989,121.522175)
        d0,s0=geometry(np.array([station[0]]),np.array([station[1]]),140.7,station,0)
        d1,s1=geometry(np.array([station[0]]),np.array([station[1]]),140.7,station,12)
        self.assertAlmostEqual(d0[0],0,places=6);self.assertTrue(4<s1[0]<7);self.assertAlmostEqual(d1[0],s1[0],places=6)
        self.assertGreater(coverage_margin(station),175)
    def test_censored(self):
        x=metrics(np.full(150,280.),np.ones(150),np.arange(150)/10)
        self.assertTrue(x["nearest_235"]["right_censored"]);self.assertEqual(x["nearest_235"]["distance_km"],150)
