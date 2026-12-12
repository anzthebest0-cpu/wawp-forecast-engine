import unittest,struct
import numpy as np
from scripts.research_satellite_method import calibration,radiance,invert,weighted_quantile,geometry,coverage_margin,metrics
class TestMethods(unittest.TestCase):
    def test_quantile(self):
        self.assertEqual(weighted_quantile([1,2,3],[1,8,1],.5),2)
        self.assertEqual(weighted_quantile([3,1,2],[1,1,8],.1),1)
    def test_invalid_weight(self):
        with self.assertRaises(ValueError):weighted_quantile([1,2],[0,1],.5)
    def test_count_flags(self):
        r,ok=radiance([0,1,65534,65535,np.nan],dict(error_count=65534,space_count=65535,bits=14,gain=.1,offset=-1))
        self.assertEqual(ok.tolist(),[True,True,False,False,False]);self.assertLess(r[0],0)
    def test_planck(self):
        c,h,k,w=299792458.,6.62607015e-34,1.380649e-23,10.4e-6
        cal=dict(c=c,h=h,k=k,wave=w,c0=0,c1=1,c2=0)
        rad=2*h*c*c/(w**5*np.expm1(h*c/(k*w*250)))/1e6
        self.assertAlmostEqual(invert([rad],cal)[0],250,places=9)
        with self.assertRaises(ValueError):invert([0],cal)
    def test_parallax(self):
        station=(-4.344989,121.522175)
        d0,s0=geometry(np.array([station[0]]),np.array([station[1]]),140.7,station,0)
        d1,s1=geometry(np.array([station[0]]),np.array([station[1]]),140.7,station,12)
        self.assertAlmostEqual(d0[0],0,places=6);self.assertTrue(4<s1[0]<7);self.assertAlmostEqual(d1[0],s1[0],places=6)
        self.assertGreater(coverage_margin(station),175)
    def test_censored(self):
        x=metrics(np.full(150,280.),np.ones(150),np.arange(150)/10)
        self.assertTrue(x["nearest_235"]["right_censored"]);self.assertEqual(x["nearest_235"]["distance_km"],150)

class BinaryHeader(unittest.TestCase):
    def block(self,gain=-.0037,offset=15.2):
        # Construct the JMA block independently with the documented packed fields.
        return struct.pack("<BHHdHHHdd9d40s",5,147,13,10.4073,14,65535,65534,gain,offset,-.116127314574,1.00099153832,-1.76961091571e-6,0.,1.,0.,299792458.,6.62606957e-34,1.3806488e-23,b"")
    def test_signed_gain_binary(self):
        b=self.block()
        self.assertEqual(len(b),147)
        cal=calibration(b)
        self.assertEqual(cal["gain"],-.0037)
        self.assertEqual(cal["offset"],15.2)
        self.assertEqual(cal["error_count"],65535)
        self.assertEqual(cal["space_count"],65534)
        self.assertAlmostEqual(cal["wave"],10.4073e-6)
        self.assertAlmostEqual(cal["c"],299792458.)
        rad,ok=radiance([0,1000,2000,5000,65535,65534],cal)
        np.testing.assert_allclose(rad[:4],[15.2,11.5,7.8,-3.3])
        self.assertEqual(ok.tolist(),[True,True,True,True,False,False])
        np.testing.assert_allclose(invert(rad[:3],cal),[330.978979,310.524688,285.845017],atol=.0002)
        with self.assertRaises(ValueError):invert(rad[:4],cal)
    def test_zero_gain_rejected(self):
        with self.assertRaises(ValueError):calibration(self.block(0))
    def test_truncated_and_wrong_band(self):
        b=self.block()
        with self.assertRaises(ValueError):calibration(b[:-1])
        bad=bytearray(b);struct.pack_into("<H",bad,3,12)
        with self.assertRaises(ValueError):calibration(bad)
    def test_nonfinite_gain_rejected(self):
        with self.assertRaises(ValueError):calibration(self.block(float("nan")))

class ReuseContract(unittest.TestCase):
    def test_reject_incomplete(self):
        from scripts.research_satellite_method import reuse_single
        with self.assertRaises(ValueError):reuse_single({"status":"incomplete"})
    def test_reject_wrong_transfer(self):
        from scripts.research_satellite_method import reuse_single,BBOX
        report=dict(schema="wawp-phase5r4b2r2-satellite-method-v1",status="single_frame_repair_pass",validation_scope="single_public_reference",planned_frames=1,validated_frames=1,bbox=BBOX,transfer_bytes=1,results=[{}])
        with self.assertRaises(ValueError):reuse_single(report)
