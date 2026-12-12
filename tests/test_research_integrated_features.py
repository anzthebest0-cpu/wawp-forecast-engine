import ast,copy,math,unittest
from pathlib import Path
import numpy as np
from scripts.research_integrated_features import *
class Integration(unittest.TestCase):
    def setUp(self):
        self.m=fixture_manifest();self.p=pick(self.m["eligible"]);self.args=(self.m,digest(self.m),digest(self.m["minute_sources"]),digest(self.p),self.p)
    def test_original_pick_equivalence(self):
        tree=ast.parse(Path("scripts/research_multiscale_pilot.py").read_text())
        fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="pick")
        ns={"digest":digest};exec(compile(ast.Module(body=[fn],type_ignores=[]),"<original-pick>","exec"),ns)
        self.assertEqual(ns["pick"](self.m["eligible"]),self.p)
    def test_tamper_before_provider(self):
        calls=[]
        def provider(*args):calls.append(args);raise AssertionError("provider called")
        bad=copy.deepcopy(self.m);bad["minute_sources"].append(["changed"])
        with self.assertRaises(ValueError):run_pilot(bad,*self.args[1:],provider,{})
        replacement=copy.deepcopy(self.p);replacement[0]=next(x for x in self.m["eligible"] if x not in self.p)
        with self.assertRaises(ValueError):run_pilot(*self.args[:4],replacement,provider,{})
        self.assertEqual(calls,[])
    def test_real_disabled(self):
        with self.assertRaises(ValueError):verify_synthetic_manifest(self.m,REAL_ELIGIBLE,*self.args[2:])
        bad=copy.deepcopy(self.m);bad["synthetic"]=False
        with self.assertRaises(ValueError):verify_synthetic_manifest(bad,digest(bad),*self.args[2:])
    def test_coastal(self):
        e=fixture_provider(self.p[0]["pair"],"event")["gfs"];c=fixture_provider(self.p[0]["pair"],"control")["gfs"]
        q=coastal_features(e,c,ARP)["q700_coastal_gkg"]
        self.assertEqual(q["domain_nodes"],64);self.assertAlmostEqual(q["event"]-q["control"],.5)
        e["fields"]["q700"][:]=np.nan
        self.assertEqual(coastal_features(e,c,ARP)["q700_coastal_gkg"]["reason"],"coverage_failed")
    def test_gfs_lead(self):
        e=fixture_provider(self.p[0]["pair"],"event")["gfs"];c=fixture_provider(self.p[0]["pair"],"control")["gfs"];e["lead_h"]=9
        with self.assertRaises(ValueError):coastal_features(e,c,ARP)
    def test_common_terrain(self):
        e=fixture_provider(self.p[0]["pair"],"event")["gfs"];c=fixture_provider(self.p[0]["pair"],"control")["gfs"]
        y,x=np.meshgrid(e["lat"],e["lon"],indexing="ij");i,j=np.argwhere((abs(y-ARP[0])<=1)&(abs(x-ARP[1])<=1))[0]
        e["fields"]["ps"][i,j]=80000;c["fields"]["u850"][i,j]=100
        result=coastal_features(e,c,ARP)["shear850_500_ms"]
        self.assertEqual(result["support"],63);self.assertAlmostEqual(result["control"],math.sqrt(13))
    def test_thermo(self):
        a=thermo(29,24,1009);b=thermo(26.5,23.5,1009.3)
        self.assertTrue(340<a["thetae_K"]<365);self.assertTrue(15<a["q_gkg"]<22)
        self.assertLess(b["thetae_K"],a["thetae_K"]);self.assertLess(b["q_gkg"],a["q_gkg"])
        with self.assertRaises(ValueError):thermo(25,26,1000)
    def test_pressure_gate(self):
        c=fixture_provider(self.p[0]["pair"],"event")["local"]
        self.assertNotIn("thetae_K_post30",surface(c,dict(synthetic=True,pressure_verified=False)))
        self.assertLess(surface(c,dict(synthetic=True,pressure_verified=True,pressure_kind="QFE"))["thetae_K_post30"],0)
        self.assertAlmostEqual(station_pressure({"QNH":1010},dict(synthetic=True,pressure_verified=True,pressure_kind="QNH_ISA",barometer_elevation_m=0)),1010)
    def test_satellite_timing(self):
        e=fixture_provider(self.p[0]["pair"],"event")["sat"];c=fixture_provider(self.p[0]["pair"],"control")["sat"]
        e[-30]["scan_end_offset"]=1
        h1,h2,_=satellite_pair(e,c,ARP)
        self.assertEqual(h1["reason"],"timing_failed");self.assertEqual(h2["reason"],"timing_failed")
    def test_satellite_missing(self):
        e=fixture_provider(self.p[0]["pair"],"event")["sat"];c=fixture_provider(self.p[0]["pair"],"control")["sat"]
        del e[-90]
        h1,h2,_=satellite_pair(e,c,ARP)
        self.assertAlmostEqual(h1["event"]-h1["control"],-5)
        self.assertEqual(h2["reason"],"missing_frame")
    def test_full_integration(self):
        calls=[]
        def provider(pair,role):
            calls.append(digest(pair));return fixture_provider(pair,role)
        rows,sec,n=run_pilot(*self.args,provider,dict(synthetic=True,pressure_verified=True,pressure_kind="QFE"))
        self.assertEqual(n,12);self.assertEqual(set(calls),{digest(x["pair"]) for x in self.p})
        self.assertEqual(len(rows),6);self.assertEqual(len(sec[0]["parallax"]),4)
        self.assertAlmostEqual(rows[0]["features"][FEATURES[1]]["event"]-rows[0]["features"][FEATURES[1]]["control"],-2)
