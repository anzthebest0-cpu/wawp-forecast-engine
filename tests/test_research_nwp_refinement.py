import unittest
from scripts.research_nwp_refinement import *
class Refinement(unittest.TestCase):
    def test_weight(self):
        self.assertTrue(np.allclose(weights(COHORTS["seven"]),old.WEIGHTS))
        self.assertTrue(np.allclose(weights(COHORTS["gfs_icon"]),[.5,.5]))
    def test_unique_support(self):
        t=datetime(2026,7,1,tzinfo=UTC)
        r=[(t-timedelta(hours=12+j),t,2.,None) for j in range(100)]
        q=support(r);self.assertEqual(q["wet_pairs"],100);self.assertEqual(q["wet_unique_ends"],1)
        self.assertIn("wet_unique_ends_lt20",reason(q))
    def test_cutoff(self):
        t=datetime(2026,7,1,tzinfo=UTC)
        r=[(t-timedelta(days=2),t+timedelta(hours=j),0.,None) for j in (-2,-1,0,1)]
        self.assertEqual(len(train_mask(r,t,60)),2)
    def test_qm_vector(self):
        self.assertAlmostEqual(map_speed(2,np.array([1.,2.,3.]),np.array([2.,4.,6.])),4)
        self.assertAlmostEqual(np.linalg.norm(rescale(np.array([1.,2.]),np.zeros(2),4.)),4)
        self.assertIsNone(rescale(np.zeros(2),np.zeros(2),4.))
    def test_block(self):
        t=datetime(2026,7,1,tzinfo=UTC)
        p={"hourly_units":{"precipitation":"mm"},"hourly":{"precipitation":[1.]*30}}
        obs={t+timedelta(hours=j):{"precipitation":.5} for j in range(1,25)}
        self.assertEqual(amounts(t,t+timedelta(hours=12),p,obs),(3.,6.))
        del obs[t+timedelta(hours=9)]
        self.assertEqual(amounts(t,t+timedelta(hours=12),p,obs),(None,6.))
        self.assertEqual(amounts(t,t+timedelta(hours=12),p,obs,12),(None,None))
