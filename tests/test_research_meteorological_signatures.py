import datetime as dt
import unittest
import numpy as np
from scripts.research_meteorological_signatures import (
    tendencies,eligible_label,split,add_sample,groups_summary,baseline,
    choose_threshold,metrics,experiment,CORE,WINDOWS
)

class TestSignatureResearch(unittest.TestCase):
    def test_tendency_and_direction_guard(self):
        a={"T":28,"Td":25,"RH":80,"QNH":1010,"WS":5,"WD":10}
        b={"T":30,"Td":26,"RH":70,"QNH":1009,"WS":3,"WD":350}
        x=tendencies(a,b,"WAWP|36|kt,deg,kt,deg,degC")
        self.assertEqual(x["WDabs"],20);self.assertEqual(x["spread"],-1)
        self.assertEqual(x["QNH"],1);self.assertEqual(x["T"],-2)
        self.assertNotIn("WDabs",tendencies(a,b,"WAWP|36L|kt,kt,kt,kt,degC"))
        self.assertNotIn("WDabs",tendencies({**a,"WS":0},b,"WAWP|36|kt,deg,kt,deg,degC"))
        self.assertEqual(tendencies(a,{},"unknown"),{})
    def test_label_uses_future_only_for_outcome(self):
        t=dt.datetime(2024,6,1,5)
        times=[t+dt.timedelta(hours=k) for k in (-2,-1,0,1)]
        h=dict(zip(times,[(0,"original_hourly")]*3+[(1.5,"original_hourly")]))
        b=dict(zip(times,[0,0,0,1.5]))
        self.assertEqual(eligible_label(t,h,b),(1,1.5))
        self.assertIsNone(eligible_label(t,h,{**b,t:0.1}))
        self.assertIsNone(eligible_label(t,h,{**b,times[-1]:None}))
        self.assertEqual(eligible_label(t,{**h,times[-1]:(.4,"original_hourly")},{**b,times[-1]:.4}),(0,.4))
        self.assertIsNone(eligible_label(t,{**h,t:(.1,"original_hourly")},{**b,t:.1}))
        self.assertEqual(split(dt.datetime(2024,12,31,16)),"selection")
    def test_group_day_support(self):
        g={};key=("development","era",1,2,"dry_previous_hour",15,"T")
        for d in range(20):
            for _ in range(4):add_sample(g,key,str(d),d)
        q=groups_summary(g)[0]
        self.assertEqual(q["days"],20);self.assertEqual(q["samples"],80)
        self.assertEqual(q["q50"],9.5)
    def test_fit_split_and_baseline(self):
        train=[{"month":1,"hour":2,"y":1},{"month":1,"hour":2,"y":0}]
        self.assertAlmostEqual(baseline(train,[{"month":1,"hour":2}])[0],.5)
        self.assertIsNone(choose_threshold([1,0],[.5,.2],["a","b"]))
        self.assertEqual(metrics([1,0],[.8,.7],["a","b"],.5)["csi"],.5)
        self.assertEqual(experiment([])["status"],"insufficient_support")
        rng=np.random.default_rng(7);rows=[]
        for stage,year in (("development",2024),("selection",2025),("test",2026)):
            for i in range(120):
                y=int(i%2==0)
                rows.append({"split":stage,"day":str(dt.date(year,1,1)+dt.timedelta(days=i)),
                    "month":1,"hour":2,"era":"era", "y":y,"x":list(rng.normal(y,1,len(CORE)*(1+len(WINDOWS))))})
        r=experiment(rows)
        self.assertEqual(r["status"],"retrospective_only")
        self.assertEqual(r["test"]["tendency"]["samples"],120)
        self.assertEqual(r["support"]["development"]["positives"],60)
        self.assertIsNotNone(r["incremental_tendency_brier_ci"])
        self.assertEqual(set(r["test"]),{"climatology","state","tendency"})

if __name__=="__main__":unittest.main()
