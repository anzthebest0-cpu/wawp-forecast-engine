import unittest,sqlite3
from datetime import datetime,timedelta,timezone
from scripts.research_nwp_validation_ledger import *
class Ledger(unittest.TestCase):
    def setUp(self):
        self.c=db(":memory:");self.i=datetime(2030,1,1,tzinfo=timezone.utc);self.v=self.i+timedelta(hours=12);self.f="a"*64
        self.k=b"synthetic_forecaster_fixture";self.l=b"synthetic_label_fixture"
        plan(self.c,[self.i],[12,13],self.f)
        self.p=dict(schema=VERSION,synthetic=True,init=self.i.isoformat(),valid=self.v.isoformat(),freeze=self.f,issued=(self.i+timedelta(hours=8,minutes=10)).isoformat(),status="issued",source_sha256="b"*64,fit_sha256="c"*64,last_source_receipt=(self.i+timedelta(hours=8)).isoformat(),last_training_valid=(self.i-timedelta(hours=3)).isoformat(),last_training_receipt=(self.i-timedelta(hours=2)).isoformat(),forecasts={"raw_T":30.,"candidate_T":28.})
    def receipt(self,p):return witnessed(p,self.i+timedelta(hours=8,minutes=11),self.k,"forecast")
    def test_score_and_absence(self):
        issue(self.c,self.p,self.receipt(self.p),self.k)
        q=dict(schema=VERSION,synthetic=True,station="WAWP",valid=self.v.isoformat(),received=(self.v+timedelta(minutes=5)).isoformat(),qc=True,unit="degC",temperature=27.)
        label(self.c,q,witnessed(q,self.v+timedelta(minutes=6),self.l,"label"),self.l)
        x=report(self.c,self.v+timedelta(hours=2),self.k,self.l)
        self.assertEqual(x["counts"]["matched"],1);self.assertEqual(x["counts"]["absent"],1);self.assertEqual(x["mae_gain"],2.)
    def test_late(self):
        with self.assertRaises(ValueError):issue(self.c,self.p,witnessed(self.p,self.i+timedelta(hours=8,minutes=21),self.k,"forecast"),self.k)
    def test_training_leak(self):
        p=dict(self.p,last_training_receipt=self.i.isoformat())
        with self.assertRaises(ValueError):issue(self.c,p,self.receipt(p),self.k)
    def test_source_leak(self):
        p=dict(self.p,last_source_receipt=(self.i+timedelta(hours=9)).isoformat())
        with self.assertRaises(ValueError):issue(self.c,p,self.receipt(p),self.k)
    def test_duplicate_and_update(self):
        issue(self.c,self.p,self.receipt(self.p),self.k)
        with self.assertRaises(sqlite3.IntegrityError):issue(self.c,self.p,self.receipt(self.p),self.k)
        with self.assertRaises(sqlite3.IntegrityError):self.c.execute("DELETE FROM issues")
    def test_signature_tamper(self):
        r=self.receipt(self.p);p=dict(self.p,forecasts={"raw_T":31.,"candidate_T":28.})
        with self.assertRaises(ValueError):issue(self.c,p,r,self.k)
    def test_no_real_records(self):
        p=dict(self.p,synthetic=False)
        with self.assertRaises(ValueError):issue(self.c,p,self.receipt(p),self.k)
    def test_boolean(self):
        p=dict(self.p,forecasts={"raw_T":True,"candidate_T":28.})
        with self.assertRaises(ValueError):issue(self.c,p,self.receipt(p),self.k)
