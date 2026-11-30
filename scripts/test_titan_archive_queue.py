import unittest
from datetime import datetime, timezone, timedelta
from titan_archive_queue import plan, REQUIRED

NOW=datetime(2026,11,30,tzinfo=timezone.utc)
def pack(days):
    return {name:{"expired":False,"expires_at":(NOW+timedelta(days=days)).isoformat(),"size_in_bytes":100} for name in REQUIRED}
def run(i):return {"id":i}
def approve(r,i):return r["id"]==i
class QueueTest(unittest.TestCase):
    def test_priority_and_gap_visibility(self):
        a={1:pack(2),2:pack(10),3:pack(-1),4:{},5:pack(1),6:pack(1)}
        del a[6][REQUIRED[-1]]
        def api(p):
            self.assertIn("actions/workflows/titan_rolling_refresh.yml/runs?",p)
            return {"total_count":6,"workflow_runs":[run(i) for i in range(1,7)]}
        result=plan(api,a.__getitem__,approve,{"generation-5.json":{}},{},NOW)
        self.assertEqual([x["run"] for x in result["recoverable"]],[1,2])
        self.assertEqual([x["run"] for x in result["source_gaps"]],[3,6])
        self.assertEqual(result["no_baseline_or_deleted"],[4])
        self.assertEqual(result["committed_marker_present"],1)
    def test_pagination_and_seed(self):
        def api(p):
            return {"total_count":2,"workflow_runs":[run(10 if p.endswith("page=1") else 20)]}
        result=plan(api,lambda r:pack(r/10),approve,{}, {30:"approved"},NOW)
        self.assertEqual([x["run"] for x in result["recoverable"]],[10,20,30])
    def test_incomplete_pagination_fails_closed(self):
        with self.assertRaises(ValueError):
            plan(lambda p:{"total_count":1,"workflow_runs":[]},lambda r:{},approve,{}, {},NOW)
    def test_empty_payload_cannot_be_recovered(self):
        a=pack(5);a[REQUIRED[-1]]["size_in_bytes"]=0
        result=plan(lambda p:{"total_count":1,"workflow_runs":[run(1)]},lambda r:a,approve,{}, {},NOW)
        self.assertEqual(result["recoverable"],[])
        self.assertEqual(result["source_gaps"][0]["run"],1)
if __name__=="__main__":unittest.main()
