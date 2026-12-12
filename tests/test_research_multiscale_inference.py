import copy,unittest,tempfile
from pathlib import Path
from scripts.research_multiscale_inference import *
class Inference(unittest.TestCase):
    def test_holm(self):
        self.assertEqual(holm([.01,.03,None,.001]),[.03,.06,None,.004])
    def test_exact_sign(self):
        self.assertEqual(sign_test([1,1,1,0]),.25)
        self.assertEqual(sign_test([0,0]),1.)
    def test_block_dependence(self):
        self.assertEqual(block_signflip([1,1,1,1],["a","a","b","b"]),.5)
        self.assertEqual(block_signflip([1,1,1,1],["a","b","c","d"]),.125)
    def test_cohort(self):
        rows=synthetic_rows();validate(rows)
        bad=copy.deepcopy(rows);bad[6]["cohort"]="pilot_6"
        with self.assertRaises(ValueError):validate(bad)
        bad=copy.deepcopy(rows);bad[0]["pair_id"]=bad[1]["pair_id"]
        with self.assertRaises(ValueError):validate(bad)
    def test_private(self):
        rows=synthetic_rows()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test.json";private_write(rows,p)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            with self.assertRaises(FileExistsError):private_write(rows,p)
    def test_missing(self):
        rows=synthetic_rows();a=summary(rows[6:],FEATURES[3],True)
        self.assertEqual(a["n"],14);self.assertIsNone(a["block_signflip_p"])
        bad=copy.deepcopy(rows);bad[0]["features"][FEATURES[0]]["event"]=None
        with self.assertRaises(ValueError):validate(bad)
    def test_no_real_rows(self):
        with self.assertRaises(ValueError):validate(synthetic_rows(),False)
        bad=synthetic_rows();bad[0]["synthetic"]=False
        with self.assertRaises(ValueError):validate(bad)
    def test_pooled_not_tested(self):
        a=summary(synthetic_rows(),FEATURES[0],False)
        self.assertEqual(a["n"],24);self.assertIsNone(a["block_signflip_p"])
    def test_ci_and_loeo(self):
        a=summary(synthetic_rows()[6:],FEATURES[0],True)
        self.assertLess(a["month_bootstrap_mean_ci"][1],0)
        self.assertLess(a["loeo_mean_range"][1],0)
    def test_hmac_domains(self):
        key=b"x"*32
        self.assertNotEqual(opaque(key,"pair","a"),opaque(key,"month","a"))
        with self.assertRaises(ValueError):opaque(b"x","pair","a")
