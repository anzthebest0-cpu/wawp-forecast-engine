import unittest,copy,json
from scripts.research_phase7 import *
from scripts.research_7_routine_once import EXPECTED,validate_request,WF
from test_research_6b_supported_path import fixture
class Phase7(unittest.TestCase):
    def test_supported_and_no_mutation(self):
        rr=fixture();before=json.dumps(rr,sort_keys=True);z=parallel({"60":rr})
        self.assertEqual(before,json.dumps(rr,sort_keys=True))
        self.assertIn(z["algorithm_comparison"]["60"]["selected"],CANDIDATES)
        self.assertEqual(z["physical_diagnostics"]["60"]["status"],"retrospective_descriptive")
        json.dumps(z,allow_nan=False)
    def test_test_labels_cannot_select(self):
        rr=fixture();a=compare_algorithm({"60":rr},"logistic")
        q=copy.deepcopy(rr)
        for r in q:
            if r["stage"]=="test":r["rain_ticks"]=0 if r["rain_ticks"] else 5
        self.assertEqual(a,compare_algorithm({"60":q},"logistic"))
    def test_tie_and_missing(self):
        z={k:{"60":{"status":"selection_only","scores":{"brier":.1}}} for k in CANDIDATES}
        self.assertEqual(choose_candidate(z,"60"),"logistic")
        z["lightgbm"]["60"]["status"]="insufficient_support"
        self.assertIsNone(choose_candidate(z,"60"))
    def test_gate(self):
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":h.EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+h.EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":WF,"GITHUB_SHA":"a"}
        args=(EXPECTED,env,EXPECTED["protocol_sha256"],EXPECTED["parent_sha"],"a",EXPECTED["commit_message"],True)
        validate_request(*args)
        with self.assertRaises(ValueError):validate_request(EXPECTED,dict(env,GITHUB_RUN_ATTEMPT="2"),*args[2:])
