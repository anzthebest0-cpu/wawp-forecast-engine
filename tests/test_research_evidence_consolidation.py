import unittest,io,zipfile,hashlib,json,tempfile
from pathlib import Path
from scripts.research_evidence_consolidation import *
class Evidence(unittest.TestCase):
    def test_catalog(self):
        x=catalog();self.assertEqual(sum(len(v) for v in x.values()),6);self.assertEqual(len({p["id"] for v in x.values() for p in v}),6)
    def test_digest_and_schema(self):
        a=io.BytesIO()
        with zipfile.ZipFile(a,"w") as z:z.writestr("a.json",json.dumps({"schema":"test"}))
        raw=a.getvalue();p=dict(size=len(raw),sha=hashlib.sha256(raw).hexdigest(),file="a.json",schema="test")
        self.assertEqual(parse_archive(raw,p),{"schema":"test"})
        with self.assertRaises(ValueError):parse_archive(raw,dict(p,sha="0"*64))
        with self.assertRaises(ValueError):parse_archive(raw,dict(p,schema="bad"))
    def test_synthesis_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):synthesize(Path(tmp))
    def test_rain_denominator(self):
        x={"groups":{"a|wet":{"complete_61":10,"candidate_both_boundaries_valid":11}}}
        with self.assertRaises(ValueError):rain(x,{})
