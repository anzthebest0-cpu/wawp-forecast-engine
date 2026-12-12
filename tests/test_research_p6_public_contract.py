"""Public reference and end-to-end synthetic aggregate; never read station archive."""
import collections as co,os,unittest,zipfile,io
from pathlib import Path
import numpy as np
from scripts.research_cohort_governance import fixture
from scripts.research_historical_extraction import build_plan,artificial_frames,artificial_local,Budget
from scripts.research_integrated_features import fixture_provider
from scripts.research_pilot_readiness import aggregate_run
from scripts.research_ci_pilot import release_projection,verify_reference_zip,FEATURES
class NumericalContract(unittest.TestCase):
    def test_public_reference(self):
        p=Path(os.environ["PUBLIC_REFERENCE_ZIP"]);verify_reference_zip(p)
        with zipfile.ZipFile(p) as z:
            for name in ("20251015_himawari.npz","20260415_himawari.npz"):
                with np.load(io.BytesIO(z.read(name)),allow_pickle=False) as a:
                    for k in ("latitude","longitude","brightness_temperature_k"):
                        self.assertEqual(a[k].shape,(326,258))
                        self.assertEqual(int(np.isfinite(a[k]).sum()),82490)
    def test_full_synthetic_aggregate_projection(self):
        _,selected=fixture();plans=build_plan(selected)
        role={m["anchor"]:r for p in plans for r,m in (("event",p["event"]),("control",p["control"]))}
        leads={m["anchor"]:m["gfs_lead"] for p in plans for m in (p["event"],p["control"])}
        days={}
        for t,r in role.items():
            for d,(rr,era,why) in artificial_local(t,r).items():
                if d not in days:days[d]=({},era,why)
                days[d][0].update(rr)
        frames={r:{o:f["height_scenarios"] for o,f in artificial_frames(r).items()} for r in ("event","control")}
        class SyntheticTransport:
            def __init__(self):
                self.budget=Budget(100);self.fail=co.Counter();self.support=co.Counter()
            def gfs(self,t):
                self.support["gfs_members"]+=1
                return dict(fixture_provider({},role[t])["gfs"],lead_h=leads[t])
            def satellite(self,t):
                self.support["satellite_frames"]+=19
                return frames[role[t]]
        x=aggregate_run(plans,days,SyntheticTransport())
        y=release_projection(x)
        self.assertEqual(y["complete_pairs"],6)
        self.assertEqual(y["locked_pairs_accessed"],0)
        self.assertEqual(y["support"]["gfs_members"],12)
        self.assertEqual(y["support"]["satellite_frames"],228)
        self.assertAlmostEqual(y["primary"][FEATURES[0]]["mean"],-5.)
        self.assertAlmostEqual(y["primary"][FEATURES[1]]["mean"],-2.)
        self.assertAlmostEqual(y["primary"][FEATURES[2]]["mean"],.5)
        self.assertIsNone(y["primary"][FEATURES[3]]["mean"])
