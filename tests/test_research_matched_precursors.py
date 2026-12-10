import unittest
import numpy as np
from unittest.mock import patch
from scripts.research_matched_precursors import (
    match_feature, summarize, month_bootstrap, weighted_quantiles, collect_issues
)

FEATURE=("T",30)
def row(day,y,value,era="A",hour=13,split="development",provenance=("checkpoint_legacy",)*4):
    return {"day":day,"month":day[:7],"hour":hour,"era":era,"split":split,
            "provenance":provenance,"y":y,"season":"Nov-Apr",
            "features":{} if value is None else {FEATURE:value}}

class TestMatchedPrecursors(unittest.TestCase):
    def test_exact_matching_and_ties(self):
        rows=[row("2024-01-01",1,2)]
        rows += [row(f"2024-01-{d:02}",0,v) for d,v in zip(range(2,7),[0,1,2,3,4])]
        rows += [row("2024-01-08",0,100,era="B"),
                 row("2024-01-09",0,100,hour=14),
                 row("2024-02-01",0,100),
                 row("2024-01-10",0,100,provenance=("original_hourly",)*4),
                 row("2024-01-11",0,None)]
        rec,ctrl,total,valid=match_feature(rows,FEATURE)
        self.assertEqual((total,valid,len(rec),len(ctrl)),(1,1,1,1))
        self.assertEqual(rec[0]["n_controls"],5)
        self.assertEqual(rec[0]["rank"],.5)
        self.assertEqual(rec[0]["diff"],0)
        self.assertEqual(summarize(rows,FEATURE)["status"],"insufficient_support")
    def test_feature_specific_controls_and_days(self):
        rows=[row("2024-01-01",1,-1),row("2024-01-02",1,None)]
        rows += [row(f"2024-01-{d:02}",0,0) for d in range(3,7)]
        rec,_,total,valid=match_feature(rows,FEATURE)
        self.assertEqual((len(rec),total,valid),(0,2,1))
        rows.append(row("2024-01-07",0,0))
        rec,_,_,_=match_feature(rows,FEATURE)
        self.assertEqual(rec[0]["rank"],0)
        self.assertEqual(rec[0]["diff"],-1)
    def test_block_interval_and_event_weighting(self):
        rows=[]
        for m in range(1,9):
            for d in range(1,4):rows.append(row(f"2024-{m:02}-{d:02}",1,-1))
            for d in range(4,10):rows.append(row(f"2024-{m:02}-{d:02}",0,0))
        s=summarize(rows,FEATURE)
        self.assertEqual(s["matched_events"],24)
        self.assertEqual(s["unique_control_issues"],48)
        self.assertEqual(s["median_paired_difference"],-1)
        self.assertEqual(s["conditional_rank_auc"],0)
        self.assertEqual(s["cliffs_delta"],-1)
        self.assertEqual(s["month_block_95ci"]["median_paired_difference"],[-1,-1])
        self.assertEqual(weighted_quantiles([0,5],[9,1])["q50"],0)
        self.assertIsNone(month_bootstrap([{"day":"2024-01-01","month":"2024-01","diff":0,"rank":.5}]))
    def test_label_control_and_trailing_features(self):
        import datetime as dt
        day=dt.date(2024,1,1)
        t=dt.datetime.combine(day,dt.time())
        # boundaries 00..06 with event 03..04, light rain 00..01;
        # construct a separate dry/light fixture using patched label helper.
        obs={m:{"T":28+m/60,"Td":25,"RH":80,"QNH":1010,"WS":4,"WD":270,"RA":0}
             for m in range(0,361,5)}
        era="WAWP|36|kt,deg,kt,deg,degC"
        hourly={t+dt.timedelta(hours=k):(0,"original_hourly") for k in range(-2,8)}
        labels={t+dt.timedelta(hours=2):(0,.4),t+dt.timedelta(hours=3):(1,2),t+dt.timedelta(hours=5):(0,0)}
        with patch("scripts.research_matched_precursors.iter_observed_days",return_value=iter([(day,obs,era)])),patch("scripts.research_matched_precursors.eligible_label",side_effect=lambda t,*args:labels.get(t)):
            result,counts=collect_issues(None,None,hourly)
        self.assertEqual(len(result),2)
        self.assertEqual(counts["development_light_excluded"],1)
        self.assertAlmostEqual(result[0]["features"][FEATURE],.5)
        self.assertEqual([r["y"] for r in result],[1,0])
if __name__=="__main__":unittest.main()
