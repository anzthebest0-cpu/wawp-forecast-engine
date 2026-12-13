import unittest
from scripts.research_astra_recovery import station_plan,nwp_plan
class Recovery(unittest.TestCase):
    def test_combined_inventory(self):
        import datetime as dt
        rows=[{"Name":"000OneMinute."+ (dt.date(2025,1,1)+dt.timedelta(days=i)).strftime("%Y%m%d")+".dat","Size":100} for i in range(250)]
        d,r=station_plan(rows[:200],[{"name":x["Name"],"size":100} for x in rows[200:]],"lag")
        self.assertEqual((len(d),len(r)),(200,50))
        d,r=station_plan(rows,[],"lag");self.assertEqual(len(d),250)
        with self.assertRaises(ValueError):station_plan(rows[:200],[],"lag")
    def test_joint_no_minutes(self):
        d,r=station_plan([{"Name":"000HLY.202608.dat","Size":100},{"Name":"000OneMinute.20260801.dat","Size":100} ],[],"joint")
        self.assertEqual(len(d),1)
    def test_caps_and_duplicate(self):
        with self.assertRaises(ValueError):station_plan([{"Name":"000HLY.202608.dat","Size":100000001}],[],"joint")
        with self.assertRaises(ValueError):station_plan([{"Name":"000HLY.202608.dat","Size":10}]*2,[],"joint")
    def test_bundle_plan(self):
        rows=[{"Name":f"single-runs-20260401-20260402-fixture{i}.zip","Size":100} for i in range(100)]
        self.assertEqual(len(nwp_plan(rows)),100)
        with self.assertRaises(ValueError):nwp_plan(rows[:99])
        with self.assertRaises(ValueError):nwp_plan([dict(x,Size=4000000) for x in rows])
