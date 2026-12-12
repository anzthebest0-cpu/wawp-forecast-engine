import unittest,datetime as dt,json
from scripts.research_ci_pilot import *
class CI(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,12,tzinfo=dt.timezone.utc)
        self.env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":REPO,"GITHUB_REF":REF,"RUNNER_ENVIRONMENT":"github-hosted"}
        self.a=dict(schema="wawp-p5-ci-approval-v1",amendment_sha256="a"*64,pilot_sha256=REAL_PILOT,approved_by="synthetic",authorization_reference="synthetic",expires_utc=(self.now+dt.timedelta(days=1)).isoformat(),temporary_ci_processing_approved=True,public_aggregate_release_approved=True,public_archive_requests_approved=True,no_locked_access=True,no_production_changes=True)
    def test_gate(self):
        self.assertTrue(check_ci_approval(json.dumps(self.a),"a"*64,self.now,self.env))
        for env in (dict(self.env,GITHUB_EVENT_NAME="push"),dict(self.env,GITHUB_REF="refs/heads/main"),dict(self.env,RUNNER_ENVIRONMENT="self-hosted")):
            with self.assertRaises(ValueError):check_ci_approval(json.dumps(self.a),"a"*64,self.now,env)
        for a in (dict(self.a,public_aggregate_release_approved=False),dict(self.a,pilot_sha256="bad"),dict(self.a,expires_utc=self.now.isoformat()),dict(self.a,temporary_ci_processing_approved=False)):
            with self.assertRaises(ValueError):check_ci_approval(json.dumps(a),"a"*64,self.now,self.env)
        with self.assertRaises(ValueError):check_ci_approval("","a"*64,self.now,self.env)
    def test_small_cell(self):
        self.assertEqual(safe_scalar_summary({"n":4,"mean":99,"median":99}),{"n":4,"mean":None,"median":None})
    def test_projection(self):
        x=dict(n=6,mean=1.,median=2.,iqr=[0,3],pair_id="private")
        y={"pairs":6,"locked_pairs_accessed":0,"status":"exploratory_complete","H4_reason":"metadata_unverified","complete_pairs":6,"primary":{k:dict(x) for k in FEATURES},"secondary":{"local|T_pre30":x,"private_date":x,"sat|-30|0|50|p10_K":x},"support":{"gfs_members":12,"private":9},"failure_counts":{},"received_bytes":100,"reserved_bytes":110,"event_date":"private"}
        y["primary"][FEATURES[3]]=dict(n=0,mean=None,median=None)
        z=release_projection(y)
        self.assertNotIn("private",json.dumps(z));self.assertNotIn("iqr",json.dumps(z));self.assertEqual(len(z["secondary"]),2)
        y["locked_pairs_accessed"]=1
        with self.assertRaises(ValueError):release_projection(y)
    def test_amendment(self):
        root=Path("audit/local_weather_signatures")
        self.assertEqual(len(validate_amendment(root/"PHASE5R4B2R3_PROTOCOL.json",root/"PHASE5R4B2R4B_P4_AMENDMENT.json",root/"PHASE5R4B2R4B_P5_CI_AMENDMENT.json")),64)
