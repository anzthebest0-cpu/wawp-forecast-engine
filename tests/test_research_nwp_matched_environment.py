import datetime as dt
import unittest
from unittest.mock import patch
from scripts.research_nwp_matched_environment import prepare,audit
from scripts.research_paired_nwp_gate import MODELS
class MatchedNWPTest(unittest.TestCase):
    def test_season_hour_matching_and_signs(self):
        rows=[]
        for i in range(1,16):
            for hour in (10,11):
                rows.append({"split":"test","month":"2026-04","hour":hour,"day":f"2026-04-{i:02}",
                             "era":"a","provenance":("original",)*4,"t":dt.datetime(2026,4,i,hour),
                             "y":int(i<=10 and hour==10)})
        # 10 events and 5 control days at 10; high-valued 11-hour controls
        # must not contaminate the matched reference.
        def fake(r,t,lag,model,records):
            return {"cape":(100 if r["y"] else 50 if r["hour"]==10 else 500),
                    "convective_inhibition":(-10 if model==MODELS[2] else 10)},True
        with patch("scripts.research_nwp_matched_environment.values",side_effect=fake):
            a=audit(rows,{})
        g=a[MODELS[0]+"_6"]["comparisons"]
        cape=next(x for x in g if x["field"]=="cape")
        self.assertEqual(cape["matched_events"],10)
        self.assertAlmostEqual(cape["conditional_rank_auc"],1)
        self.assertAlmostEqual(cape["median_paired_difference"],50)
        self.assertIsNone(cape["month_block_95ci"])
        self.assertLess(cape["unmatched_rank_auc"],.5)
        cin=next(x for x in a[MODELS[2]+"_6"]["comparisons"] if x["field"]=="convective_inhibition")
        self.assertEqual(cin["reported_sign_counts"]["negative"],30)
    def test_light_rain_excluded_and_source_provenance(self):
        era="WAWP|36|kt,deg,kt,deg,degC"
        r={"day":"2026-04-02","hour":12,"era":era,"light":0,"y":1}
        t=dt.datetime(2026,4,2,4)
        h={t+dt.timedelta(hours=k):(0,"original_hourly") for k in (-2,-1,0,1)}
        a=prepare([r,{**r,"light":1,"y":0}],h)
        self.assertEqual(len(a),1)
        self.assertEqual(a[0]["provenance"],("original_hourly",)*4)
if __name__=="__main__":unittest.main()
