import copy,os,secrets,tempfile,unittest
from pathlib import Path
from cryptography.exceptions import InvalidTag
from scripts.research_cohort_governance import *
from scripts.research_cohort_governance import _verify
class Governance(unittest.TestCase):
    def setUp(self):
        self.m,self.p=fixture();self.args=(digest(self.m),digest(self.m["minute_sources"]),digest(self.p),self.m["original_manifest_sha256"])
        self.key=secrets.token_bytes(32);self.rows,self.allowed=feature_fixture(self.p,self.key)
    def test_frozen_cohort(self):
        self.assertEqual(_verify(self.m,*self.args),self.p)
        self.assertEqual(len(self.p),6)
    def test_manifest_and_source_tamper(self):
        m=copy.deepcopy(self.m);m["minute_sources"][0][1]="a"*64
        with self.assertRaises(ValueError):_verify(m,*self.args)
        with self.assertRaises(ValueError):_verify(self.m,self.args[0],"a"*64,*self.args[2:])
    def test_real_pins_reject_fixture(self):
        with self.assertRaises(ValueError):verify_real_manifest(self.m,{"source":[],"pairs":[]})
        with self.assertRaises(ValueError):_verify(self.m,REAL_ELIGIBLE,REAL_SOURCES,REAL_PILOT,ORIGINAL)
    def test_reorder_and_locked_substitution(self):
        for bad in (list(reversed(self.p)),self.p[:-1]+[next(x for x in self.m["eligible"] if x not in self.p)]):
            with self.assertRaises(ValueError):verify_requested(self.p,bad,digest(self.p))
    def test_minute_sources(self):
        f=self.m["minute_sources"]
        self.assertGreater(verify_minute_sources(self.p,f,f),0)
        for bad in (f[:-1],f+[f[0]],[[f[0][0],"b"*64,f[0][2]]]+f[1:]):
            with self.assertRaises(ValueError):verify_minute_sources(self.p,f,bad)
    def test_key_separation(self):
        a,b=keys(self.key);self.assertEqual(len(a),32);self.assertNotEqual(a,b)
        with self.assertRaises(ValueError):keys(b"short")
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.enc";write_synthetic(self.rows,p,self.key,self.allowed)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            self.assertNotIn(self.rows[0]["pair_id"].encode(),p.read_bytes())
            self.assertEqual(read_synthetic(p,self.key,self.allowed),self.rows)
            with self.assertRaises(FileExistsError):write_synthetic(self.rows,p,self.key,self.allowed)
            with self.assertRaises(InvalidTag):read_synthetic(p,secrets.token_bytes(32),self.allowed)
            data=bytearray(p.read_bytes());data[-1]^=1;p.write_bytes(data)
            with self.assertRaises(InvalidTag):read_synthetic(p,self.key,self.allowed)
    def test_random_nonce(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/"a",Path(d)/"b"
            write_synthetic(self.rows,a,self.key,self.allowed);write_synthetic(self.rows,b,self.key,self.allowed)
            self.assertNotEqual(a.read_bytes(),b.read_bytes())
    def test_permission_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a";q=Path(d)/"b";p.symlink_to(q)
            with self.assertRaises(OSError):write_synthetic(self.rows,p,self.key,self.allowed)
            os.chmod(d,0o755)
            with self.assertRaises(ValueError):write_synthetic(self.rows,q,self.key,self.allowed)
    def test_disallow_real_and_raw(self):
        for key,val in (("synthetic",False),("timestamp","arbitrary")):
            rows=copy.deepcopy(self.rows);rows[0][key]=val
            with self.assertRaises(ValueError):validate_rows(rows,self.allowed)
        rows=copy.deepcopy(self.rows);rows[0]["features"][FEATURES[0]]["event"]=float("nan")
        with self.assertRaises(ValueError):validate_rows(rows,self.allowed)
    def test_metadata_fail_closed(self):
        self.assertFalse(metadata_readiness({})["verified"])
        self.assertEqual(len(metadata_readiness({})["missing_fields"]),len(METADATA_REQUIRED))
        self.assertFalse(metadata_readiness({k:"unreviewed" for k in METADATA_REQUIRED})["verified"])
