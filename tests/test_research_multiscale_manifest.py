import datetime as dt,unittest
from scripts.research_multiscale_manifest import H,WITA,candidates,match,local,digest,merge_sources
class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.t=dt.datetime(2025,3,5,6)
    def window(self,t,rain=0,era="a"):
        return {t+j*H:(rain if j==1 else 0,era) for j in (-2,-1,0,1,2)}
    def test_match(self):
        t=self.t;c=t+48*H
        hourly={**self.window(t,2),**self.window(c)}
        e,d,q=candidates(hourly)
        pairs,_=match(e,d,1)
        self.assertEqual(len(pairs),1)
        self.assertEqual(pairs[0]["event_utc"],t.isoformat())
        self.assertEqual(pairs[0]["control_utc"],c.isoformat())
        self.assertEqual(pairs,match(e,d,1)[0])
    def test_missing_or_wet_antecedent(self):
        for val in (None,1):
            h=self.window(self.t,2);h[self.t-H]=(val,"a")
            e,d,q=candidates(h)
            self.assertEqual(sum(map(len,e.values())),0)
    def test_header_transition(self):
        h=self.window(self.t,2);h[self.t-H]=(0,"b")
        self.assertFalse(candidates(h)[0])
    def test_control_future_wet(self):
        h=self.window(self.t);h[self.t+2*H]=(2,"a")
        self.assertFalse(candidates(h)[1])
    def test_no_reuse(self):
        t=self.t;c=t+48*H;k=(2025,3,14,"a")
        pairs,_=match({k:[t,t+96*H]},{k:[c]},2)
        self.assertEqual(len(pairs),1)
    def test_month_and_header_exact(self):
        t=self.t;c=t+48*H
        pairs,_=match({(2025,3,14,"a"):[t]},{(2025,3,14,"b"):[c]},1)
        self.assertEqual(pairs,[])
    def test_provenance_transition(self):
        h=self.window(self.t,2,"checkpoint_legacy")
        h[self.t-H]=(0,"original_hourly:a")
        self.assertFalse(candidates(h)[0])
    def test_provenance_pair(self):
        t=self.t;c=t+48*H
        e,d,_=candidates({**self.window(t,2,"checkpoint_legacy"),**self.window(c,0,"original_hourly:a")})
        self.assertEqual(match(e,d,1)[0],[])
    def test_no_legacy_fill_inside_original_or_quarantined_month(self):
        a=dt.datetime(2025,3,1);b=dt.datetime(2025,4,1);c=dt.datetime(2025,5,1)
        merged=merge_sources({a:(None,"original_hourly:a")},{a:1,a+H:2,b:3,c:4},{"202503","202504"})
        self.assertEqual(merged,{a:(None,"original_hourly:a"),c:(4,"checkpoint_legacy")})
