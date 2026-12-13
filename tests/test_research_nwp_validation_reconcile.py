import unittest,tempfile,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from scripts.research_nwp_validation_reconcile import compare,write_aggregate
from src.retrospective_observations import COLUMNS
class Reconcile(unittest.TestCase):
    def test_conflicting_month_writes_aggregate_and_stays_quarantined(self):
        t=datetime(2026,8,1,tzinfo=timezone.utc)
        a={t+timedelta(hours=j):dict.fromkeys(COLUMNS,1.) for j in range(24)}
        b={k:dict(v) for k,v in a.items()};b[t]["precipitation"]=2.
        q={k:dict(v) for k,v in a.items()}
        conflicts={"202608":compare(a,b)}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"out"/"aggregate.json"
            result=write_aggregate(p,{},q,conflicts,{"202608":{"drive":a,"release":b}},{"202608":"quarantined_conflict"},{"202608":{}},{"202608":{}})
            self.assertEqual(json.loads(p.read_text()),result)
            self.assertEqual(result["months"]["202608"]["status"],"quarantined_conflict")
            self.assertNotIn("original",result["months"]["202608"])
            self.assertEqual(result["conflicts"]["202608"]["drive_vs_checkpoint"]["fields"]["precipitation"]["equal"],24)
            self.assertEqual(result["conflicts"]["202608"]["release_vs_checkpoint"]["fields"]["precipitation"]["different"],1)
            self.assertFalse(result["checkpoint_overlap_equal_support"])
    def test_nonfinite_not_counted_as_equal(self):
        t=datetime(2026,8,1,tzinfo=timezone.utc)
        a={t:dict.fromkeys(COLUMNS,float("nan"))};b={t:dict.fromkeys(COLUMNS,1.)}
        self.assertEqual(compare(a,b)["fields"]["precipitation"],{"one_missing":1})
    def test_equal_overlap(self):
        t=datetime(2026,7,1,tzinfo=timezone.utc)
        a={t+timedelta(hours=j):dict.fromkeys(COLUMNS,1.) for j in range(24)}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"result.json"
            x=write_aggregate(p,a,a,{}, {},{"202607":"parsed"},{"202607":{}},{})
            self.assertTrue(x["checkpoint_overlap_equal_support"])
            self.assertEqual(x["months"]["202607"]["original"]["valid_rain_hours"],24)
