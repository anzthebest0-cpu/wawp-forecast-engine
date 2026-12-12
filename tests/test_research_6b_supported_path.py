"""Exercise supported synthetic numerical cases, not only empty/support gates."""
import datetime as dt,json,unittest
import numpy as np
from scripts.research_historical_robustness import parallel,partition,exposure,labels
def fixture():
    rng=np.random.default_rng(604);rows=[]
    for stage,start,n in (("train",dt.date(2025,1,1),120),("selection",dt.date(2025,11,2),55),("test",dt.date(2026,1,2),140)):
        for i in range(n):
            day=start+dt.timedelta(days=i)
            for j in range(4):
                positive=(i+j)%3!=0;rain=15 if positive and j%2 else 5 if positive else 0
                clock=[float(x) for x in rng.normal(size=6)]
                state=[float(x) for x in rng.normal(size=7)]+[.2,.5] if j%2 else [float(x) for x in rng.normal(size=7)]+[0.,0.]
                p=[float(x) for x in rng.normal(loc=.3 if positive else -.3,size=3)]
                rows.append(dict(stage=stage,day=day.isoformat(),minute=360+60*j,month=day.month,source="checkpoint_legacy" if i%2 else "original_hourly",dry=j%2==0,rain_ticks=rain,clock=clock,state=state,pressure_raw=p,pressure_residual=[x-.1 for x in p],wind=rng.normal(size=12).tolist(),thermo=rng.normal(size=9).tolist()))
    return rows
class SupportedNumericalPath(unittest.TestCase):
    def test_four_workers_on_supported_synthetic_rows(self):
        rr=fixture();before=json.dumps(rr,sort_keys=True);z=parallel({"60":rr})
        self.assertEqual(before,json.dumps(rr,sort_keys=True))
        self.assertEqual(z["pressure"]["60"]["0.5"]["overall"]["status"],"exploratory")
        self.assertEqual(z["baselines"]["60"]["pressure_without_recent_rain"]["status"],"exploratory")
        self.assertEqual(z["wind"]["60"]["pre_to_post"]["status"],"exploratory")
        self.assertIn("scores",z["calibration"]["60"]["pressure_raw"])
        self.assertIn("persistence",z["calibration"]["60"])
        self.assertEqual(z["wind"]["60"]["pre_to_pre_selection"]["status"],"insufficient_training_or_test")
        json.dumps(z,allow_nan=False)
