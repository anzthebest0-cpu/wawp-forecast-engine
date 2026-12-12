import unittest
from scripts.research_6b_routine_once import *
class Once(unittest.TestCase):
    def test_exact_scope_and_commit(self):
        e={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":h.EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+h.EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":WF,"GITHUB_SHA":"fixture-head"}
        args=[EXPECTED,e,EXPECTED["protocol_sha256"],EXPECTED["parent_sha"],"fixture-head",EXPECTED["commit_message"],True]
        validate_request(*args)
        for i,v in [(0,dict(EXPECTED,scope="multiscale_p6")),(1,dict(e,GITHUB_RUN_ATTEMPT="2")),(1,dict(e,GITHUB_REF="refs/heads/main")),(1,dict(e,GITHUB_EVENT_NAME="pull_request")),(2,"wrong"),(3,"wrong"),(4,"wrong"),(5,"wrong"),(6,False)]:
            x=list(args);x[i]=v
            with self.assertRaises(ValueError):validate_request(*x)
