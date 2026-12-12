import unittest,datetime as dt
from scripts.research_astra_lagged import *
class Lag(unittest.TestCase):
    def test_exact_feature_end_and_no_future(self):
        seen=[]
        def get(m,k):
            seen.append(m);return {"T":26.,"Td":24.,"RH":88.,"QNH":1010.+m*.01,"WS":3.,"WD":90.,"RA":0.}[k]
        f=strict_features(get,0,3)
        self.assertIsNotNone(f);self.assertEqual(max(seen),-3);self.assertEqual(min(seen),-67)
        self.assertAlmostEqual(f[0][3],1009.97)
        self.assertAlmostEqual(f[1][1],.3)
    def test_missing_interior(self):
        def get(m,k):return None if m==-23 and k=="T" else {"T":26.,"Td":24.,"RH":88.,"QNH":1010.,"WS":3.,"WD":90.,"RA":0.}[k]
        self.assertIsNone(strict_features(get,0,3))
    def test_label_alignment(self):
        t=dt.datetime(2025,6,1,12);f=([26,24,88,1010,3,0,3,0,0],[0,0,0],[],[])
        bins={t+j*M:(2,"era","original_hourly") for j in (15,30,45,60)}
        a,b=pair(t,"era",f,f,bins,{})
        self.assertEqual(a["rain_ticks"],8);self.assertEqual(b["minute"],20*60)
        self.assertEqual(pair(t,"era",f,f,{t+15*M:(2,"era","original_hourly")},{}),None)
        a,b=pair(t,"era",f,f,{}, {t:(0.,"original_hourly"),t+H:(.5,"original_hourly")},True)
        self.assertEqual(b["rain_ticks"],5)
    def test_purge(self):
        t=h.SELECT
        f=([26,24,88,1010,3,0,3,0,0],[0,0,0],[],[])
        self.assertIsNone(row(t,"era",f,5,"original_hourly"))
    def test_comparison_fixed(self):
        rows=[]
        for d in range(110):
            t=dt.datetime(2025,3,1)+d*dt.timedelta(days=1) if d<60 else dt.datetime(2025,10,4)+(d-60)*dt.timedelta(days=1)
            for j in range(4):
                event=(d+j)%3==0
                f=([26,24,88,1010,3,0,3,0,0],[float(event),0,0],[],[])
                a=row(t+j*15*M,"era",f,5 if event else 0,"original_hourly")
                rows.append((a,dict(a)))
        z=compare(rows);self.assertEqual(z["status"],"selection_development_only")
        self.assertEqual(z["results"]["zero_strict"]["models"]["pressure_raw"]["brier"],z["results"]["lag3_strict"]["models"]["pressure_raw"]["brier"])
