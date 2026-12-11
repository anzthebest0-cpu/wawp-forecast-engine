import datetime as dt
import unittest
from scripts.research_paired_nwp_gate import expected_cycle,issue,values,gate,deterministic,MODELS
from scripts.audit_multiscale_archive import UTC

class TestPairedGate(unittest.TestCase):
    def test_wita_and_cycle(self):
        t=issue({"day":"2026-04-02","hour":9})
        self.assertEqual(t,dt.datetime(2026,4,2,1,tzinfo=UTC))
        self.assertEqual(expected_cycle(t,6),dt.datetime(2026,4,1,12,tzinfo=UTC))
        self.assertEqual(expected_cycle(t,12),dt.datetime(2026,4,1,12,tzinfo=UTC))
        t=dt.datetime(2026,4,2,6,tzinfo=UTC)
        self.assertEqual(expected_cycle(t,6).hour,0)
        self.assertEqual(expected_cycle(t,12).day,1)
    def test_precipitation_next_valid_and_no_fallback(self):
        t=dt.datetime(2026,4,2,6,tzinfo=UTC)
        cycle=expected_cycle(t,6);model=MODELS[0]
        record={"unit_issues":[]}
        payload={"hourly":{"precipitation":list(range(24)),"cape":[100]*24,"relative_humidity_2m":[101]*24},
                 "hourly_units":{"precipitation":"mm","cape":"J/kg","relative_humidity_2m":"%"}}
        data={(model,cycle):(record,payload)}
        v,ok=values({},t,6,model,data)
        self.assertTrue(ok);self.assertEqual(v["precipitation"],7);self.assertEqual(v["cape"],100)
        self.assertNotIn("relative_humidity_2m",v)
        self.assertEqual(values({},t,12,model,data),({},False))
    def test_support_and_fixed_rain_threshold(self):
        rows=[{"day":"2026-04-02","y":1}]*100
        self.assertEqual(gate(rows)["status"],"insufficient_event_support")
        d=deterministic([1,0,1,0],[1.5,2,0,0])
        self.assertEqual((d["hits"],d["false_alarms"],d["misses"]),(1,1,1))
        self.assertAlmostEqual(d["csi"],1/3)
if __name__=="__main__":unittest.main()
