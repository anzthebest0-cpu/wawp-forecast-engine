import unittest,copy
from datetime import datetime,timedelta,timezone
from scripts.research_astra_clock_v2 import *
class AuditClock(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2027,1,2,12,tzinfo=UTC);self.c,self.e=times(self.t)
        self.f={"status":"synthetic_fixture_only","station":"WAWP","schema":"fixture-minute-v2","era":"fixture","time":"2027-01-01T00:00:00Z","target":"60","feature_lag_minutes":3,"cutoff_minutes":2,"bundle_sha256":"a"*64}
        self.rows=[dict(valid=stamp(self.e-timedelta(minutes=i)),first_receipt=stamp(self.e-timedelta(minutes=i)),station="WAWP",schema="fixture-minute-v2",era="fixture",synthetic=True,fields=dict(T=26,Td=24,RH=88,QNH=1010,WS=3,WD=90,RA=0)) for i in range(65)]
        self.p={k:.2 for k in NAMES}
        self.end=self.t+timedelta(hours=1)
        self.l=dict(schema="wawp-synthetic-rain-v2",source="synthetic_fixture",station="WAWP",unit="mm",qc=True,target="60",start=stamp(self.t),end=stamp(self.end),received=stamp(self.end),rain_mm=.5)
        self.nwp=[dict(model=k,init="2027-01-02T00:00:00Z",start=stamp(self.t),end=stamp(self.end),first_receipt="2027-01-02T08:00:00Z",synthetic=True,native_hourly=True,original_cycle=True,receipt_verified=True,qc=True,unit="mm",rain_mm=.2) for k in ("GFS","ICON")]
    def issue(self,rows=None,inferred=None,sealed=None):
        return issue("60",self.t,self.rows if rows is None else rows,self.f,self.p,inferred or self.c,sealed or self.t-timedelta(seconds=1))
    def test_happy(self):
        f=self.issue();self.assertEqual(f["status"],"issued");self.assertEqual(ledger([("60",self.t)],[f],[self.l],self.end)["matched"],1)
    def test_late(self):
        q=copy.deepcopy(self.rows);q[0]["first_receipt"]=stamp(self.t+timedelta(seconds=60));self.assertEqual(self.issue(q)["status"],"missing_forecast")
        self.assertEqual(self.issue(sealed=self.t)["status"],"missing_forecast")
    def test_stale_and_impossible_receipt(self):
        for v in (stamp(self.e-timedelta(days=1)),stamp(self.e+timedelta(seconds=1))):
            q=copy.deepcopy(self.rows);q[0]["valid"]=v
            with self.assertRaises(ValueError):hybrid(self.t,q,self.f,self.nwp,["GFS","ICON"])
    def test_missing_and_era(self):
        self.assertEqual(self.issue(self.rows[:-1])["status"],"missing_forecast")
        q=copy.deepcopy(self.rows);q[0]["era"]="other";self.assertEqual(self.issue(q)["status"],"missing_forecast")
    def test_expected_absent(self):
        s=expected(self.t,self.t+timedelta(hours=1),["60","direct_hourly_60"]);self.assertEqual(len(s),5);self.assertEqual(ledger(s,[],[],self.end)["absent_slot"],5)
    def test_equivalent_timestamp_duplicates(self):
        f=self.issue();g=dict(f,issue=f["issue"].replace("+00:00","Z"))
        with self.assertRaises(ValueError):ledger([("60",self.t)],[f,g],[],self.end)
        with self.assertRaises(ValueError):ledger([("60",self.t)],[f],[self.l,dict(self.l,start=self.l["start"].replace("+00:00","Z"))],self.end)
    def test_boolean_and_invalid_label(self):
        for field,value in (("rain_mm",True),("unit","in"),("qc",1),("received",stamp(self.t))):
            with self.assertRaises(ValueError):label_event(self.issue(),dict(self.l,**{field:value}),self.end)
    def test_maturity(self):
        f=self.issue();self.assertEqual(ledger([("60",self.t)],[f],[],self.t)["pending_label"],1)
        self.assertEqual(ledger([("60",self.t)],[f],[],self.end)["missing_label"],1)
        with self.assertRaises(ValueError):label_event(f,self.l,self.t)
    def test_bad_freeze(self):
        self.f["status"]="real"
        with self.assertRaises(ValueError):self.issue()
    def test_duplicate_minute(self):
        self.assertEqual(self.issue(self.rows+[self.rows[0]])["status"],"missing_forecast")
    def test_hybrid_native_and_cycles(self):
        self.assertEqual(hybrid(self.t,self.rows,self.f,self.nwp,["GFS","ICON"])["status"],"eligible")
        for k,v in (("native_hourly",False),("first_receipt",stamp(self.t)),("end",stamp(self.end+timedelta(hours=1)))):
            q=[self.nwp[0],dict(self.nwp[1],**{k:v})];self.assertEqual(hybrid(self.t,self.rows,self.f,q,["GFS","ICON"])["status"],"missing_common_cycle")
        with self.assertRaises(ValueError):hybrid(self.t,self.rows,self.f,[self.nwp[0],dict(self.nwp[1],init="2027-01-02T01:00:00Z")],["GFS","ICON"])
    def test_hybrid_conflicting_revisions(self):
        with self.assertRaises(ValueError):hybrid(self.t,self.rows,self.f,self.nwp+[dict(self.nwp[0],rain_mm=.3)],["GFS","ICON"])
