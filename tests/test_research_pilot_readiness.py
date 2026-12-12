import datetime as dt,unittest,tempfile,os,json
from pathlib import Path
from unittest.mock import patch
from scripts.research_pilot_readiness import *
class Readiness(unittest.TestCase):
    def approval(self):
        now=dt.datetime(2026,12,12,tzinfo=dt.timezone.utc)
        return now,dict(schema="wawp-p4-local-pilot-approval-v1",amendment_sha256="a"*64,pilot_sha256=REAL_PILOT,approved_by="synthetic",authorization_reference="synthetic",expires_utc=(now+dt.timedelta(days=1)).isoformat(),local_aggregate_only=True,public_archive_requests_approved=True,no_locked_access=True,no_production_changes=True)
    def test_approval(self):
        n,a=self.approval();self.assertTrue(check_approval(a,"a"*64,n))
        for k,v in (("pilot_sha256","bad"),("no_locked_access",False),("expires_utc",n.isoformat()),("approved_by","")):
            with self.assertRaises(ValueError):check_approval(dict(a,**{k:v}),"a"*64,n)
    def test_ci_denial(self):
        with patch.dict(os.environ,{"GITHUB_ACTIONS":"true"}):
            with self.assertRaises(ValueError):assert_local()
    def test_private_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"aggregate.json";write_aggregate(p,{"synthetic":True})
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
            self.assertEqual(private_read(p),{"synthetic":True})
            with self.assertRaises(FileExistsError):write_aggregate(p,{})
            p.chmod(0o644)
            with self.assertRaises(ValueError):private_read(p)
    def test_small_cells(self):
        self.assertIsNone(summarize([1,2,3,4,None])["mean"])
        self.assertEqual(summarize([1,2,3,4,5,None])["mean"],3)
    def test_unselected_transport(self):
        from scripts.research_cohort_governance import fixture
        _,s=fixture();p=build_plan(s);x=Transport(p,{},Budget(100))
        with self.assertRaises(ValueError):x.gfs(dt.datetime(2000,1,1))
        self.assertEqual(x.budget.calls,0)
    def test_native_feature_math(self):
        from scripts.research_historical_extraction import artificial_frames
        a,b=[{o:f["height_scenarios"] for o,f in artificial_frames(r).items()} for r in ("event","control")]
        q,s=primary_and_secondary(a,b)
        self.assertAlmostEqual(q[FEATURES[0]],-5);self.assertAlmostEqual(q[FEATURES[1]],-2)
        del a[-90];q,_=primary_and_secondary(a,b);self.assertIsNone(q[FEATURES[1]])
    def test_candidate_pins(self):
        self.assertEqual(AMENDMENT["base_protocol_sha256"],PROTOCOL_SHA)
        self.assertEqual(AMENDMENT["pilot_sha256"],REAL_PILOT)
        self.assertFalse(AMENDMENT["authorization"]["real_pilot"])
        self.assertFalse(AMENDMENT["authorization"]["locked"])
