import unittest
from datetime import datetime,timedelta,timezone
from scripts.research_astra_calibration import *
class Calibration(unittest.TestCase):
    def test_coherent(self):
        for b in ([2,-4,5],[-3,7,-3]):
            z=apply(27,26,dict(bias=b,local_hour_active=True))
            for k in ("cap","depression"):
                self.assertLessEqual(z[k]["Td"],z[k]["T"]);self.assertTrue(0<z[k]["RH"]<=100)
        with self.assertRaises(ValueError):apply(25,26,dict(bias=[0,0,0],local_hour_active=True))
    def test_past_only(self):
        t=datetime(2027,2,1,tzinfo=timezone.utc);rows=[]
        for day in range(2,22):
            for h in range(6):
                v=t-timedelta(days=day,hours=h);i=v-timedelta(hours=12)
                rows.append(dict(init=i,valid=v,obs_receipt=v,forecast_receipt=i+timedelta(hours=8),lead_band="12-24",T=28,Td=25,obs_T=26,obs_Td=24))
        f=fit(rows,t,8,"12-24");self.assertIsNotNone(f);self.assertEqual(f["bias"],[2,1,1])
        q=dict(rows[0],obs_receipt=t+timedelta(hours=1),obs_T=50,obs_Td=30)
        self.assertEqual(f,fit(rows+[q],t,8,"12-24"))
        self.assertIsNone(fit(rows[:6],t,8,"12-24"))
