import datetime as dt,unittest
import numpy as np
from scripts.research_fixed_clock_prediction import (
    M,START,SELECT,TEST,split,causal_rain,features,assemble,design,experiment,scores,paired
)

class FixedClockTests(unittest.TestCase):
    def test_counter_reset_and_no_future_access(self):
        def get(m,f):
            if m>15:raise AssertionError("future feature access")
            return 2. if m==0 else 0.1 if m>0 else 1.
        self.assertEqual(causal_rain(get,15,15),1)
        self.assertIsNone(causal_rain(lambda m,f:None if m==4 else 0.,15,15))
        self.assertIsNone(causal_rain(lambda m,f:1. if m==3 else 0.,15,15))
    def test_features_are_past_only(self):
        def get(m,f):
            if m>15:raise AssertionError("future feature access")
            return {"RA":0.,"T":28.,"Td":25.,"RH":80.,"QNH":1010.,"WS":3.,"WD":270.}[f]
        f=features(get,15)
        self.assertEqual([len(x) for x in f],[9,3,12,9])
        self.assertEqual(f[0][-2:],[0.,0.])
        self.assertEqual(f[1],[0.,0.,0.])
    def test_fixed_future_labels_and_split_purge(self):
        daily=[(dt.date(2025,1,i),"A",[0.,0.,0.,0.]) for i in range(1,22)]
        f=([0.]*9,[0.]*3,[0.]*12,[0.]*9)
        t=TEST+120*M
        issues=[(t,"A",f),(TEST+15*M,"A",f),(SELECT-15*M,"A",f)]
        bins={t+15*M:(2,"A","legacy"),t+30*M:(3,"A","legacy"),
              t:(100,"A","legacy")}
        rows,_=assemble(daily,issues,bins,30)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["rain_ticks"],5)
        self.assertEqual(rows[0]["stage"],"test")
        self.assertTrue(rows[0]["dry"])
        self.assertEqual(len(design(rows,"combined")[0]),39)
        del bins[t+15*M]
        self.assertFalse(assemble(daily,issues,bins,30)[0])
    def test_header_and_provenance_gate(self):
        daily=[(dt.date(2025,1,i),"A",[0.,0.,0.,0.]) for i in range(1,22)]
        f=([0.]*9,[0.]*3,[0.]*12,[0.]*9);t=TEST+120*M
        issues=[(t,"A",f)]
        bins={t+15*M:(0,"A","legacy"),t+30*M:(0,"A","original")}
        self.assertFalse(assemble(daily,issues,bins,30)[0])
        bins[t+30*M]=(0,"B","legacy")
        self.assertFalse(assemble(daily,issues,bins,30)[0])
    def test_split_and_scores(self):
        self.assertEqual(split(START-M),"outside")
        self.assertEqual(split(SELECT),"selection")
        self.assertEqual(split(TEST),"test")
        y=np.array([1,0,1,0]);p=np.array([.9,.8,.1,.1])
        s=scores(y,p,.5)
        self.assertEqual((s["hits"],s["false_alarms"],s["misses"]),(1,1,1))
        self.assertAlmostEqual(s["csi"],1/3)
        self.assertIsNone(paired(y,p,p,["2026-01-01"]*4,7))
        self.assertEqual(experiment([],0.5)["status"],"insufficient_support")
if __name__=="__main__":unittest.main()
