import unittest,tempfile,os,datetime as dt,copy
from pathlib import Path
from scripts.research_phase9 import *
from test_research_6b_supported_path import fixture
class Phase9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tr=[r for r in fixture() if r["stage"]=="train"]
        cls.bundle=fit_training(cls.tr,"60")
        cls.freeze={"status":"synthetic_fixture_only","time":"2027-01-01T00:00:00+00:00","training_digest":cls.bundle["training_digest"]}
        cls.issue=dt.datetime(2027,1,1,2,tzinfo=UTC)
    def records(self):
        rows=[]
        for m in range(-64,1):
            t=self.issue+dt.timedelta(minutes=m)
            rows.append({"valid":iso(t),"received":iso(t),"era":"fixture","fields":{"T":26.0,"Td":24.0,"RH":88.0,"QNH":1010+.001*m,"WS":3.0,"WD":90.0,"RA":0.0}})
        return rows
    def forecast(self):return issue_record(self.bundle,self.freeze,self.issue,self.issue,self.records())
    def label(self):
        end=self.issue+dt.timedelta(hours=1)
        return {"source":"synthetic_fixture","qc_passed":True,"target":"60","start":iso(self.issue),"end":iso(end),"received":iso(end),"rain_mm":.5}
    def test_full_capture_match(self):
        f=self.forecast();self.assertEqual(f["status"],"issued");self.assertEqual(set(f["probabilities"]),set(NAMES))
        l=self.label();now=utc(l["end"])
        self.assertEqual(verify_record(f,l,now)["event"],1)
        c,m=score_pairs([f],[l],now);self.assertEqual(c["matched"],1)
        with self.assertRaises(ValueError):score_pairs([f,f],[l],now)
    def test_missing_and_future(self):
        self.assertEqual(issue_record(self.bundle,self.freeze,self.issue,self.issue,self.records()[:-1])["status"],"missing_features")
        rec=self.records();rec[-1]["received"]=iso(self.issue+dt.timedelta(minutes=1))
        with self.assertRaises(ValueError):issue_record(self.bundle,self.freeze,self.issue,self.issue,rec)
        with self.assertRaises(ValueError):verify_record(self.forecast(),self.label(),self.issue)
    def test_wrong_interval_and_no_activation(self):
        f=self.forecast();l=self.label();l["start"]=iso(self.issue-dt.timedelta(minutes=15))
        with self.assertRaises(ValueError):verify_record(f,l,utc(l["end"]))
        with self.assertRaises(ValueError):issue_record(self.bundle,dict(self.freeze,status="real"),self.issue,self.issue,self.records())
    def test_private_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d,0o700);write_once(d,"receipt.json",self.freeze)
            self.assertEqual((Path(d)/"receipt.json").stat().st_mode&0o777,0o600)
            with self.assertRaises(FileExistsError):write_once(d,"receipt.json",self.freeze)
    def test_no_training_leakage(self):
        with self.assertRaises(ValueError):fit_training(fixture(),"60")
    def test_missing_label_and_pending(self):
        f=self.forecast();c,_=score_pairs([f],[],self.issue);self.assertEqual(c["pending"],1)
        c,_=score_pairs([f],[],self.issue+dt.timedelta(hours=1));self.assertEqual(c["missing_label"],1)
