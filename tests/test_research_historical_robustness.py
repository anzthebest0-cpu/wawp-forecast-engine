import unittest,json,datetime as dt
import numpy as np
from scripts.research_historical_robustness import *
class Robustness(unittest.TestCase):
    def test_protocol(self):self.assertEqual(len(protocol()),64)
    def test_gate(self):
        n=dt.datetime(2026,12,12,tzinfo=dt.timezone.utc)
        e={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted"}
        a=dict(schema="wawp-6b-ci-approval-v1",protocol_sha256="x",approved_by="fixture",authorization_reference="fixture",expires_utc=(n+H).isoformat(),temporary_ci_processing_approved=True,public_aggregate_release_approved=True,no_production_changes=True,no_locked_atmospheric_access=True)
        gate(json.dumps(a),"x",e,n)
        with self.assertRaises(ValueError):gate(json.dumps(a),"x",dict(e,GITHUB_EVENT_NAME="push"),n)
        with self.assertRaises(ValueError):gate(json.dumps(dict(a,public_aggregate_release_approved=False)),"x",e,n)
    def test_hourly_label(self):
        daily=[(dt.date(2025,1,i),"A",[0.,0.,0.,0.]) for i in range(1,22)]
        t=TEST+120*M;f=([0.]*9,[0.]*3,[0.]*12,[0.]*9)
        rows=direct_hourly(daily,[(t,"A",f)],{t:(0.,"original"),t+H:(1.5,"original")})
        self.assertEqual(rows[0]["rain_ticks"],15)
        self.assertEqual(direct_hourly(daily,[(t,"A",f)],{t:(0.,"legacy"),t+H:(1.5,"original")}),[])
    def test_no_rain_design(self):
        r=dict(clock=[1]*6,state=[2]*7+[99,99],pressure_raw=[3]*3)
        self.assertEqual(X([r],"no_rain").shape,(1,13));self.assertFalse((X([r],"no_rain_pressure")==99).any())
    def test_regime(self):
        self.assertEqual(exposure(dict(day="2025-09-30",minute=1380)),"transition")
        self.assertEqual(exposure(dict(day="2025-11-01",minute=120)),"post_improved_reported")
    def test_small_cells(self):
        self.assertEqual(group_metrics([],0.5,{},"state"),{"status":"insufficient_public_support"})
        self.assertEqual(reliability(np.zeros(200),np.zeros(200)),[])
    def test_parallel_insufficient(self):
        x=parallel({"15":[]})
        self.assertEqual(set(x),set(WORKERS))
