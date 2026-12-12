import unittest,copy
from scripts.research_hybrid_h0 import join
class Hybrid(unittest.TestCase):
    def setUp(self):
        self.t="2027-01-02T12:00:00+00:00"
        self.a=dict(issue=self.t,latest_valid=self.t,received=self.t,qc=True,receipt_verified=True)
        self.r=dict(init="2027-01-02T00:00:00+00:00",start=self.t,end="2027-01-02T13:00:00+00:00",original_cycle=True,unit="mm",receipt_verified=True,received="2027-01-02T08:00:00+00:00",qc=True,model="GFS",rain_mm=.2)
        self.rows=[self.r,dict(self.r,model="IFS",rain_mm=.4)]
    def test_exact_common(self):
        x=join(self.t,self.a,self.rows,["GFS","IFS"]);self.assertEqual(x["status"],"eligible");self.assertEqual(x["lead_hours"],12)
    def test_no_future_or_disaggregation(self):
        with self.assertRaises(ValueError):join("2027-01-02T12:15:00+00:00",self.a,self.rows,["GFS","IFS"])
        for k,v in (("received","2027-01-02T12:01:00+00:00"),("end","2027-01-02T15:00:00+00:00"),("receipt_verified",False),("original_cycle",False)):
            self.assertEqual(join(self.t,self.a,[self.r,dict(self.rows[1],**{k:v})],["GFS","IFS"])["status"],"missing_common_cycle")
    def test_no_mixed_cycles(self):
        self.assertEqual(join(self.t,self.a,[self.r,dict(self.rows[1],init="2027-01-02T06:00:00+00:00")],["GFS","IFS"])["status"],"missing_common_cycle")
    def test_duplicate_and_awos_leakage(self):
        with self.assertRaises(ValueError):join(self.t,self.a,self.rows+[self.r],["GFS","IFS"])
        with self.assertRaises(ValueError):join(self.t,dict(self.a,received="2027-01-02T12:01:00+00:00"),self.rows,["GFS","IFS"])
    def test_replay_is_not_prospective(self):
        q=[dict(x,receipt_verified=False,received=None) for x in self.rows]
        self.assertEqual(join(self.t,self.a,q,["GFS","IFS"])["status"],"missing_common_cycle")
        self.assertEqual(join(self.t,self.a,q,["GFS","IFS"],mode="retrospective")["mode"],"retrospective")
