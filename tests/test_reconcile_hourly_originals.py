import tempfile,unittest
from pathlib import Path
from scripts.reconcile_hourly_originals import compare,reconcile

HEADER="Hourly Report for WAWP\nSTN YYYYMMDD GG QFE36 QFF36 TEMP36 DEWP36 RH36 WD36 WS36 WD36 WS36 RA36\n- 10 10 60 60\nhPa hPa degC degC % deg kt deg kt mm\n"
def put(folder,hours,rain=0):
    p=folder/"000HLY.202608.dat"
    p.write_text(HEADER+"".join(f"000 20260801 {h:02d} 10100 10100 260 240 90 90 3 90 3 {rain if h==0 else 0}\n" for h in hours))
    return p
class ReconciliationTests(unittest.TestCase):
    def test_extension_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"drive";b=Path(tmp)/"release";a.mkdir();b.mkdir()
            p=put(a,[0,1,2]);q=put(b,[0,1])
            self.assertEqual(compare(p,q)["status"],"drive_strict_extension")
            self.assertEqual(reconcile(a,b)[0]["202608"],p)
            put(b,[0,1],rain=2)
            self.assertEqual(compare(p,q)["overlap_rain_differences"],1)
            self.assertNotIn("202608",reconcile(a,b)[0])
    def test_nonappend_difference_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"drive";b=Path(tmp)/"release";a.mkdir();b.mkdir()
            p=put(a,[0,2]);q=put(b,[2])
            self.assertEqual(compare(p,q)["status"],"nonappend_coverage_difference")
    def test_equivalent_and_reverse_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"drive";b=Path(tmp)/"release";a.mkdir();b.mkdir()
            p=put(a,[0]);q=put(b,[0])
            self.assertEqual(compare(p,q)["status"],"equivalent_records")
            put(b,[0,1])
            self.assertEqual(compare(p,q)["status"],"release_strict_extension")
if __name__=="__main__":unittest.main()
