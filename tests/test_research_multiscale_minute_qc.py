import unittest,datetime as dt
from scripts.research_multiscale_minute_qc import case,required_days,accepted_era,H,M
ERA="WAWP|ids|kt,deg,kt,deg,C,C,%,hPa,ft,mm,W/m2"
class QC(unittest.TestCase):
    def build(self,wet=True):
        t=dt.datetime(2025,3,5,6);rows={}
        for m in range(-184,121):
            rain=1.5 if wet and (16<=m<=60) else 0.
            rows[t.hour*60+m]=dict(QNH=1010.,T=28.,Td=25.,RH=80.,WS=3.,WD=90.,RA=rain)
        h={t+j*H:(1.5 if wet and j==1 else 0.,"checkpoint_legacy") for j in range(-3,3)}
        return t,h,{t.date():(rows,ERA,None)}
    def test_event(self):
        t,h,d=self.build();x=case(t,"event","checkpoint_legacy",h,d)
        self.assertEqual(x["errors"],[]);self.assertEqual(x["onset"],15)
    def test_control(self):
        t,h,d=self.build(False);self.assertEqual(case(t,"control","checkpoint_legacy",h,d)["errors"],[])
    def test_boundary(self):
        t,h,d=self.build();h[t+H]=(2.,"checkpoint_legacy")
        self.assertIn("hourly_minute_boundary_mismatch",case(t,"event","checkpoint_legacy",h,d)["errors"])
    def test_missing_extra_hour(self):
        t,h,d=self.build();del h[t-3*H]
        self.assertIn("missing_sixth_or_other_hourly_boundary",case(t,"event","checkpoint_legacy",h,d)["errors"])
    def test_missing_timestamp(self):
        t,h,d=self.build();del d[t.date()][0][t.hour*60]
        self.assertIn("minute_timestamp_gap",case(t,"event","checkpoint_legacy",h,d)["errors"])
    def test_missing_endpoint(self):
        t,h,d=self.build();d[t.date()][0][t.hour*60]["QNH"]=None
        self.assertIn("local_endpoint_missing",case(t,"event","checkpoint_legacy",h,d)["errors"])
    def test_cross_day(self):
        p=dict(event_utc="2025-03-05T00:00:00",control_utc="2025-03-07T23:00:00")
        self.assertEqual(len(required_days([p])),4)
    def test_header(self):
        self.assertTrue(accepted_era(ERA));self.assertFalse(accepted_era(ERA.replace("deg","kt")))
