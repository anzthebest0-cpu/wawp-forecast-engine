import datetime as dt,unittest
from scripts.research_hourly_episodes import H,episodes,summarize,inspect_window,choose_cases
class HourlyEpisodeTests(unittest.TestCase):
    def setUp(self):
        self.t=dt.datetime(2026,1,1)
    def rows(self,vals):
        return {self.t+i*H:(v,"original_hourly") for i,v in enumerate(vals) if v is not None}
    def test_missing_censors_not_dry(self):
        r=self.rows([0,1,2,None,3,0])
        e=episodes(r,self.t,self.t+5*H)
        self.assertEqual([x["duration"] for x in e],[2,1])
        self.assertTrue(e[0]["right_censored"])
        self.assertTrue(e[1]["left_censored"])
        self.assertFalse(e[0]["left_censored"])
        self.assertFalse(e[1]["right_censored"])
    def test_legacy_and_redevelopment(self):
        r=self.rows([0,0,0,2,0,2,3,0])
        c=summarize(r,self.t,self.t+7*H)["target_support"]["2026|1h|original_hourly"]
        self.assertEqual(c["legacy_three_dry_event"],1)
        self.assertEqual(c["one_dry_onset_ge_1.5mm"],2)
        self.assertEqual(c["redevelopment_after_one_dry"],1)
        self.assertEqual(c["wet_to_all_wet"],1)
    def test_no_future_bridge(self):
        r=self.rows([0,None,2])
        c=summarize(r,self.t,self.t+2*H)
        self.assertFalse(c["target_support"])
    def test_delayed_reset(self):
        a=[2.]+[0.]*30+[1.]*30+[0.]
        z=inspect_window(a)
        self.assertEqual(z["old_boundary_to_first_minute_drop"],1)
        self.assertEqual(z["ending_interval_nondecreasing"],1)
        self.assertEqual(z["legacy_window_nondecreasing"],0)
        self.assertEqual(z["following_minute_drop"],1)
        a[31]=None
        self.assertIsNone(inspect_window(a))
    def test_selection_requires_both_days(self):
        r=self.rows([0,2,2,0])
        q=choose_cases(r,{self.t.date()})
        self.assertEqual({x["kind"] for x in q},{"dry_to_wet","strong_dry_to_wet","wet_to_wet","wet_to_dry"})
if __name__=="__main__":unittest.main()
