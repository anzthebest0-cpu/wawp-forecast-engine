import unittest
from datetime import datetime, timezone
from titan_drive_quota import QuotaPacer, QuotaDeferred, retry_after, operational_busy
class Clock:
    def __init__(self):self.now=0;self.waits=[]
    def clock(self):return self.now
    def sleep(self,s):self.waits.append(s);self.now+=s
class QuotaTests(unittest.TestCase):
    def make(self):
        c=Clock()
        return c,QuotaPacer(c.clock,c.sleep,lambda:0)
    def test_learned_spacing_persists_after_success(self):
        c,p=self.make()
        p.pace();p.pace();self.assertEqual(c.now,15)
        p.observe(403,{"rateLimitExceeded"})
        p.pace();self.assertEqual(c.now,45)
        p.observe(200,set());p.pace();self.assertEqual(c.now,75)
        self.assertEqual(p.report(),{"drive_api_calls":4,"rate_limit_responses":1,"minimum_spacing_seconds":30})
    def test_exponential_spacing_and_circuit(self):
        c,p=self.make()
        for gap in [30,60,120]:
            p.pace();p.observe(429,set());self.assertEqual(p.interval,gap)
        p.pace()
        with self.assertRaises(QuotaDeferred):p.observe(403,{"userRateLimitExceeded"})
        self.assertEqual(p.calls,4);self.assertEqual(p.rate_limits,4)
    def test_retry_after_honored_and_long_wait_deferred(self):
        c,p=self.make();p.pace();p.observe(429,set(),"90")
        p.pace();self.assertEqual(c.now,90)
        with self.assertRaises(QuotaDeferred):p.observe(429,set(),"301")
        self.assertEqual(retry_after("Mon, 30 Nov 2026 00:02:00 GMT",datetime(2026,11,30,tzinfo=timezone.utc)),120)
        self.assertEqual(retry_after("garbage"),0)
    def test_permission_denial_is_not_quota(self):
        _,p=self.make();p.observe(403,{"insufficientFilePermissions"})
        self.assertEqual(p.rate_limits,0);self.assertEqual(p.interval,15)
    def test_active_point_refresh_preempts_archive(self):
        calls=[]
        def api(q):
            calls.append(q)
            return {"total_count":int(q.endswith("status=in_progress"))}
        self.assertEqual(operational_busy(api),{"workflow":"wawp_model_only_refresh.yml","state":"in_progress"})
        self.assertEqual(len(calls),2)
    def test_shadow_and_no_active_workflow(self):
        self.assertEqual(operational_busy(lambda q:{"total_count":int("shadow" in q and q.endswith("status=pending"))}),{"workflow":"wawp_shadow_research.yml","state":"pending"})
        self.assertIsNone(operational_busy(lambda q:{"total_count":0}))
        with self.assertRaises(ValueError):operational_busy(lambda q:{"total_count":-1})
if __name__=="__main__":unittest.main()
