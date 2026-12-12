import unittest,json,copy
from scripts.research_phase8 import *
from scripts.research_8_routine_once import EXPECTED,validate_request,WF
from test_research_6b_supported_path import fixture
class Phase8(unittest.TestCase):
    def test_dimensions_and_supported(self):
        rr=fixture();before=json.dumps(rr,sort_keys=True)
        self.assertEqual([matrix(rr,k).shape[1] for k in VARIANTS],[8,13,16,15,18])
        z=parallel({"60":rr})
        self.assertEqual(before,json.dumps(rr,sort_keys=True))
        for k in CANDIDATES:
            self.assertEqual(z[k]["60"]["status"],"selection_only")
            self.assertEqual(z[k]["60"]["pressure_without_rain"]["status"],"exploratory")
        json.dumps(z,allow_nan=False)
    def test_2026_exclusion(self):
        rr=fixture();q=copy.deepcopy(rr)
        for r in q:
            if r["stage"]=="test":r["rain_ticks"]=0;r["pressure_raw"]=[99]*3
        self.assertEqual(worker({"60":rr},"logistic"),worker({"60":q},"logistic"))
    def test_gate(self):
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":h.EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+h.EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":WF,"GITHUB_SHA":"a"}
        args=(EXPECTED,env,EXPECTED["protocol_sha256"],EXPECTED["parent_sha"],"a",EXPECTED["commit_message"],True)
        validate_request(*args)
        with self.assertRaises(ValueError):validate_request(EXPECTED,dict(env,GITHUB_RUN_ATTEMPT="2"),*args[2:])
