import unittest
import numpy as np
from scripts.research_astra_robust_joint import pred,fit
from scripts.research_astra_robust_lag import sample_power
class Robust(unittest.TestCase):
    def test_constrained(self):
        t,c,l=pred(np.array([27.,30.]),np.array([25.,29.]),np.array([[2,1],[-1,-2],[.2,-.1]]))
        self.assertTrue(np.all(c<=t));self.assertTrue(np.all(l<=t))
    def test_fit_past_mask(self):
        e=np.ones((200,3,2));e[180:]=999
        d=np.arange(200)//6;h=np.zeros(200);mask=np.arange(200)<180
        f,a=fit(e,d,h,mask,0);self.assertTrue(a);self.assertTrue(np.all(f==1))
    def test_small_power(self):
        import datetime as dt
        self.assertEqual(sample_power([dt.datetime(2025,1,1)],np.array([.01]),np.array([1]))["status"],"insufficient_blocks")
