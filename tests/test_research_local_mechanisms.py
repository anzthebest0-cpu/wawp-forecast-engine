import datetime as dt,unittest
from scripts.research_local_mechanisms import vector,projection,regime,transitions,delta,match_rank,circulation,disturbances,LEADS,H,WITA

class LocalMechanismTests(unittest.TestCase):
    def test_vector_encoding_and_axis(self):
        self.assertEqual(vector(0,None),(0.,0.))
        self.assertIsNone(vector(3,0))
        self.assertIsNone(vector(3,None))
        self.assertAlmostEqual(projection(vector(4,270),270),4.)
        self.assertAlmostEqual(projection(vector(4,90),270),-4.)
        self.assertAlmostEqual(projection(vector(4,360),270),0.)
        self.assertEqual(regime(1.999),0)
        self.assertEqual(regime(-2),-1)
    def test_persistent_transition_not_single_bin(self):
        self.assertFalse(transitions([-1,-1,-1,1,0,1,0]))
        self.assertEqual(transitions([-1,-1,-1,0,1,1,1,0,-1,-1,-1]),
                         {"toward_land_proxy":75,"toward_sea_proxy":135})
    def test_delta_missing_values_and_vector(self):
        def get(m,f):
            if f=="QNH":return 1000.+(m/30)
            if f=="T":return 28.-m/30
            if f=="Td":return None
            if f=="WS":return 3.
            if f=="WD":return 90. if m<=0 else 270.
        d=delta(get,30,wind=True)
        self.assertAlmostEqual(d["QNH"],1.)
        self.assertAlmostEqual(d["T"],-1.)
        self.assertNotIn("spread",d)
        self.assertAlmostEqual(d["vector_change"],6.)
        self.assertNotIn("u",delta(get,30,wind=False))
    def test_clock_day_coverage(self):
        day=dt.date(2025,1,1)
        start=dt.datetime.combine(day,dt.time())-WITA
        hourly={start+j*H:(0.,"original") for j in range(1,25)}
        rr={m:("A",vector(3,270)) for m in range(15,1441,15)}
        c=circulation(hourly,{day:rr})
        self.assertEqual(c["support"]["complete_dry_days"],1)
        self.assertEqual(c["groups"]["2025|01|dry|270|2"]["hour_00_positive"],4)
        del rr[15]
        self.assertEqual(circulation(hourly,{day:rr})["support"]["incomplete_or_header_change"],1)
    def test_matched_joint_requires_distinct_other_days(self):
        daily=[(dt.date(2025,1,i),"A",[0.,0.,0.,0.]) for i in range(1,21)]
        control={"QNH":0.,"T":0.,"vector_change":0.}
        event={"QNH":.3,"T":-.6,"vector_change":3.}
        cc=[(dt.date(2026,1,i),[control]*len(LEADS)) for i in range(1,7)]
        ee=[(dt.date(2026,1,7),[event]*len(LEADS))]
        key=("experimental_first_wet_bin","legacy","A",2026,1,480)
        d=disturbances(daily,{key:[cc,[],ee]})
        j=d["joint"]["experimental_first_wet_bin|legacy|2026|ge1.5mm|0"]
        self.assertEqual(j["event_joint_fraction"],1.)
        self.assertEqual(j["event_weighted_control_joint_fraction"],0.)
        p=d["profiles"]["experimental_first_wet_bin|legacy|2026|ge1.5mm|0|T"]
        self.assertEqual(p["conditional_rank"],0.)
        self.assertIsNone(p["event_block_7d"])
        self.assertFalse(disturbances(daily,{key:[cc[:4],[],ee]})["profiles"])
        self.assertAlmostEqual(match_rank(1.,[0.,1.,2.]),.5)
if __name__=="__main__":unittest.main()
