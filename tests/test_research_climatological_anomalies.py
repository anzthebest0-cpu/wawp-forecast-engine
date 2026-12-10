import datetime as dt
import unittest
from unittest.mock import patch
import numpy as np
from scripts.research_climatological_anomalies import (
    collect,fit_reference,apply_reference,design,experiment,paired_block,reliability,
    N_STATE,P_IDX,WINDOWS,
)

def row(day,era="A",raw=1.,month=1,hour=12,y=0,stage="development"):
    return {"day":day,"era":era,"month":month,"hour":hour,"split":stage,
            "state":[28.,25.,80.,1010.,5.,3.],
            "raw":[raw]*(N_STATE*len(WINDOWS)),"y":y}

class TestAnomaly(unittest.TestCase):
    def test_reference_support_and_sensor_guard(self):
        rows=[row(f"2024-01-{i:02}",raw=2.) for i in range(1,21)]
        ref=fit_reference(rows,"same_header")
        query=[row("2026-01-01",raw=3.,y=1),row("2026-02-01",raw=3.,month=2),
               row("2026-01-02",era="B",y=1)]
        out,c=apply_reference(query,ref,"same_header")
        self.assertEqual(len(out),2)
        self.assertEqual(out[0]["anomaly"],[1.]*30)
        self.assertEqual(out[0]["ref_level"],"month_hour")
        self.assertEqual(out[1]["ref_level"],"hour")
        self.assertEqual(c["unavailable_events"],1)
        self.assertFalse(fit_reference(rows[:19],"same_header"))
        # Many repeated issues from one date do not manufacture date support.
        self.assertFalse(fit_reference([rows[0]]*50,"pooled"))
        p=fit_reference(rows,"pooled")
        self.assertEqual(len(apply_reference(query,p,"pooled")[0]),3)

    def test_reference_never_uses_future_label(self):
        day=dt.date(2024,1,1);t=dt.datetime.combine(day,dt.time())
        obs={m:{"T":28+m/60,"Td":25,"RH":80,"QNH":1010,"WS":4,"WD":270,"RA":0}
             for m in range(0,361,5)}
        era="WAWP|36|kt,deg,kt,deg,degC"
        # Last issue 06 has three observed dry preceding boundaries;
        # next hourly boundary intentionally absent. Reference still eligible.
        hourly={t+dt.timedelta(hours=k):(0,"original_hourly") for k in range(7)}
        with patch("scripts.research_climatological_anomalies.iter_observed_days",
                   return_value=iter([(day,obs,era)])):
            refs,labels,_=collect(None,None,hourly)
        self.assertEqual(len(refs),5)
        self.assertEqual(len(labels),4)
        self.assertAlmostEqual(refs[-1]["raw"][0],5/60)

    def test_feature_dimensions_and_pressure_indices(self):
        r=row("2024-01-01")
        r["raw"]=list(range(30));r["anomaly"]=[x-1 for x in r["raw"]]
        self.assertEqual(P_IDX,[3,9,15,21,27])
        self.assertEqual(design([r],"state").shape,(1,10))
        self.assertEqual(design([r],"raw").shape,(1,40))
        self.assertEqual(design([r],"pressure_anomaly")[0,-5:].tolist(),[2,8,14,20,26])
        self.assertEqual(reliability(np.array([0,1]),np.array([0.,1.]))[-1]["events"],1)

    def test_chronological_no_reference_from_test(self):
        refs=[row(f"2024-01-{d:02}",era="A",raw=1.) for d in range(1,25)]
        test=[row(f"2026-01-{d:02}",era="B",raw=100.,stage="test",y=1) for d in range(1,25)]
        r=experiment(refs+test,test,"same_header",("development",),None)
        self.assertEqual(r["reference_rows"],24)
        self.assertEqual(r["reference_coverage"]["test"]["unavailable_events"],24)
        self.assertEqual(r["status"],"insufficient_support")
        self.assertIsNone(paired_block(np.array([1,0]),np.array([.1,.1]),np.array([.2,.1]),["2026-01-01","2026-01-02"],7))

if __name__=="__main__":unittest.main()
