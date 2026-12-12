import datetime as dt,json,unittest
from unittest.mock import patch
from scripts.research_shared_scope import *
class Scope(unittest.TestCase):
    def setUp(self):
        self.n=dt.datetime(2026,12,12,tzinfo=dt.timezone.utc)
        self.e={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted"}
        self.a=dict(schema="wawp-shared-existing-authorization-v1",approved_by="fixture",authorization_reference="synthetic fixture",expires_utc=(self.n+dt.timedelta(days=1)).isoformat(),temporary_ci_processing_approved=True,public_aggregate_release_approved=True,public_archive_requests_approved=True,no_production_changes=True,no_locked_atmospheric_access=True,scope=sorted(SCOPES))
    def test_pins(self):self.assertEqual(validate_manifest(),EXPECTED)
    def test_historical(self):
        k,v=translate(json.dumps(self.a),"historical_6b",self.e,self.n)
        self.assertEqual(k,"WAWP_RESEARCH_6B_CI_APPROVAL");self.assertEqual(v["protocol_sha256"],EXPECTED["historical_protocol_sha256"])
    def test_pilot(self):
        # Readiness workers have distinct dependency sets; test translation against actual gate in pilot CI, mock on history CI.
        import importlib.util
        if importlib.util.find_spec("satpy") is None or importlib.util.find_spec("eccodes") is None:self.skipTest("native dependencies installed in pilot readiness")
        k,v=translate(json.dumps(self.a),"multiscale_p6",self.e,self.n)
        self.assertEqual(k,"WAWP_RESEARCH_PILOT_CI_APPROVAL");self.assertEqual(v["pilot_sha256"],EXPECTED["pilot_sha256"])
    def test_scope_denial(self):
        for a in (dict(self.a,scope=["multiscale_p6"]),dict(self.a,public_aggregate_release_approved=False),dict(self.a,expires_utc=self.n.isoformat()),dict(self.a,approved_by="AUTHORIZED_APPROVER")):
            with self.assertRaises(ValueError):translate(json.dumps(a),"historical_6b",self.e,self.n)
        with self.assertRaises(ValueError):translate("", "historical_6b",self.e,self.n)
        with self.assertRaises(ValueError):translate(json.dumps(self.a),"historical_6b",dict(self.e,GITHUB_EVENT_NAME="push"),self.n)
        with self.assertRaises(ValueError):translate(json.dumps(dict(self.a,public_archive_requests_approved=False)),"multiscale_p6",self.e,self.n)
