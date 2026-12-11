import unittest
import numpy as np
from scripts.research_himawari_segments import compare
class CompareTests(unittest.TestCase):
    def ref(self):
        return {k:np.ones((82490,),dtype="float32") for k in ("latitude","longitude","brightness_temperature_k")}
    def test_agrees(self):
        a=self.ref();self.assertEqual(compare(a,{k:v.copy() for k,v in a.items()})["status"],"agrees")
    def test_shape(self):
        a=self.ref();b=self.ref();b["latitude"]=b["latitude"][:-1]
        self.assertEqual(compare(a,b)["status"],"shape_mismatch")
    def test_mask(self):
        a=self.ref();b=self.ref();b["latitude"][0]=np.nan
        self.assertEqual(compare(a,b)["status"],"geolocation_mask_mismatch")
    def test_bt_mask(self):
        a=self.ref();b=self.ref();b["brightness_temperature_k"][0]=np.nan
        self.assertEqual(compare(a,b)["status"],"brightness_temperature_mask_mismatch")
    def test_mismatch(self):
        a=self.ref();b=self.ref();b["brightness_temperature_k"][0]+=.01
        self.assertEqual(compare(a,b)["status"],"numeric_mismatch")
