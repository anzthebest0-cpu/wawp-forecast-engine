import unittest,ast
from pathlib import Path
import numpy as np
from scripts.research_spherical_ops import canonical,convergence,paired_mean,R
class Spherical(unittest.TestCase):
    def setUp(self):
        self.lat=np.arange(-6,.01,.25);self.lon=np.arange(119,124.01,.25)
        self.y,self.x=np.meshgrid(np.deg2rad(self.lat),np.deg2rad(self.lon),indexing="ij")
    def test_native_descending_order(self):
        y,x=np.meshgrid(self.lat[::-1],self.lon,indexing="ij")
        yy,xx,g=canonical(y.ravel(),x.ravel(),y.ravel())
        np.testing.assert_array_equal(yy,self.lat);np.testing.assert_array_equal(g[:,0],self.lat)
    def test_solid_body(self):
        c=convergence(10*np.cos(self.y),np.zeros_like(self.y),self.lat,self.lon)
        self.assertLess(np.max(np.abs(c)),1e-12)
    def test_northward(self):
        c=convergence(np.zeros_like(self.y),np.full_like(self.y,10),self.lat,self.lon)
        expected=10*np.tan(self.y[1:-1,1:-1])/R
        self.assertTrue(np.all(c<0));self.assertLess(np.max(np.abs((c-expected)/expected)),1e-3)
    def test_wave(self):
        u=np.sin(4*self.x)*np.cos(4*self.y);v=np.cos(4*self.x)*np.sin(4*self.y)
        y=self.y[1:-1,1:-1];x=self.x[1:-1,1:-1]
        expected=-(8*np.cos(4*x)*np.cos(4*y)-np.cos(4*x)*np.sin(4*y)*np.tan(y))/(R*np.cos(y))
        # zonal derivative is not multiplied by cos(phi); meridional is.
        expected=-(4*np.cos(4*x)*np.cos(4*y)+4*np.cos(4*x)*np.cos(4*y)*np.cos(y)-np.cos(4*x)*np.sin(4*y)*np.sin(y))/(R*np.cos(y))
        c=convergence(u,v,self.lat,self.lon)
        self.assertLess(np.max(np.abs(c-expected))/np.max(np.abs(expected)),1e-4)
    def test_invalid_axes(self):
        with self.assertRaises(ValueError):convergence(self.y,self.x,self.lat[::-1],self.lon)
    def test_common_mask(self):
        a=np.array([[1.,100.],[3.,4.]]);b=np.array([[1.,np.nan],[3.,4.]])
        e,c,n=paired_mean(a,b,[-5.,0.]);self.assertEqual(n,3);self.assertEqual(e,c)
    def test_terrain_stencil(self):
        valid=np.ones_like(self.y,dtype=bool);valid[5,5]=False
        c=convergence(self.y,self.x,self.lat,self.lon,valid)
        self.assertEqual(np.isnan(c).sum(),5)
    def test_original_pilot_derivative(self):
        # Compile the actual original nested function, not an independent copy.
        tree=ast.parse(Path("scripts/research_multiscale_pilot.py").read_text())
        func=next(x for x in ast.walk(tree) if isinstance(x,ast.FunctionDef) and x.name=="conv")
        scope=dict(np=np,dx=np.deg2rad(.25),cos=np.cos(np.deg2rad(self.lat))[:,None],radius=R)
        exec(compile(ast.Module(body=[func],type_ignores=[]),"<pilot-conv>","exec"),scope)
        u=np.zeros_like(self.y);v=np.full_like(self.y,10.)
        c=scope["conv"](u,v)
        np.testing.assert_allclose(c,convergence(u,v,self.lat,self.lon),rtol=1e-9,atol=1e-15)
