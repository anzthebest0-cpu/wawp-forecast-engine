import unittest,datetime as dt,json,copy
import numpy as np
from scripts.research_phase6c import *
from scripts.research_6c_routine_once import EXPECTED,validate_request,WF
from test_research_6b_supported_path import fixture
class Test6C(unittest.TestCase):
    def test_intercept(self):
        p=np.full(100,.3);y=np.array([1]*20+[0]*80)
        a=intercept(p,y);self.assertAlmostEqual(apply_intercept(p,a).mean(),.2)
    def test_supported_workers_and_no_mutation(self):
        rr=fixture()
        # Add pre-relocation late test dates with sufficient artificial support.
        for i,r in enumerate(copy.deepcopy([r for r in rr if r["stage"]=="train"][:280])):
            d=dt.date(2025,7,2)+dt.timedelta(days=i//4)
            r["day"]=d.isoformat();r["month"]=d.month;rr.append(r)
        before=json.dumps(rr,sort_keys=True);z=parallel({"60":rr})
        self.assertEqual(before,json.dumps(rr,sort_keys=True))
        self.assertEqual(z["dry_antecedent"]["60"]["status"],"exploratory")
        self.assertEqual(z["intercept_recalibration"]["60"]["calibrated"]["status"],"exploratory")
        self.assertEqual(z["pressure_thermo_interaction"]["60"]["incremental_interactions"]["status"],"exploratory")
        self.assertEqual(z["wind_temporal_sensitivity"]["60"]["pre_early_to_pre_late"]["overall"]["status"],"exploratory")
        json.dumps(z,allow_nan=False)
    def test_selection_not_test_calibration(self):
        rr=fixture();a=recalibration({"60":rr})
        changed=copy.deepcopy(rr)
        for r in changed:
            if r["stage"]=="test":r["rain_ticks"]=0 if r["rain_ticks"] else 5
        b=recalibration({"60":changed})
        self.assertEqual(a["60"]["calibrated"]["models"]["state"]["mean_probability"],b["60"]["calibrated"]["models"]["state"]["mean_probability"])
    def test_request(self):
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":h.EXPECTED["repository"],"GITHUB_REF":"refs/heads/"+h.EXPECTED["branch"],"RUNNER_ENVIRONMENT":"github-hosted","GITHUB_RUN_ATTEMPT":"1","GITHUB_WORKFLOW":WF,"GITHUB_SHA":"a"}
        args=(EXPECTED,env,EXPECTED["protocol_sha256"],EXPECTED["parent_sha"],"a",EXPECTED["commit_message"],True)
        validate_request(*args)
        with self.assertRaises(ValueError):validate_request(EXPECTED,dict(env,GITHUB_RUN_ATTEMPT="2"),*args[2:])
