"""Visual scale and geometry regression tests; actual renderer smoke tests in CI."""
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, to_rgba
from PIL import Image
from spatial_v3_style import DOMAINS, MISSING, DIAGNOSTIC, product_palette, colorbar_ticks, figure, raster

RAIN=[0,.1,1,2,5,10,20,30,50,75,100,150]
RH=list(range(0,111,10))
PRESSURE=list(range(990,1021,2))

class Cartography(unittest.TestCase):
    def test_rain_boundary_colors(self):
        cm,extend,_=product_palette("rain",RAIN,"YlGnBu")
        self.assertEqual(extend,"max")
        self.assertEqual(cm.N,len(RAIN)-1)
        norm=BoundaryNorm(RAIN,cm.N)
        np.testing.assert_array_equal(norm(RAIN[:-1]),np.arange(cm.N))
        np.testing.assert_allclose(cm(norm(0)),to_rgba("#f3f3ef"))
        self.assertNotEqual(tuple(cm(norm(.1))),tuple(cm(norm(0))))
        self.assertNotEqual(tuple(cm(norm(150))),tuple(cm(norm(100))))
        np.testing.assert_allclose(cm(np.ma.masked),to_rgba(MISSING))

    def test_physical_extensions_and_signs(self):
        colors,ext,note=product_palette("rh850",RH,"BrBG")
        self.assertEqual(ext,"both")
        np.testing.assert_allclose(colors(10),to_rgba(DIAGNOSTIC))
        self.assertIn("diagnostic",note)
        self.assertNotEqual(colors(-1),colors(11))
        self.assertEqual(product_palette("cin",[-400,-100,0],"Blues_r")[1],"min")
        self.assertEqual(product_palette("wind925",[0,2,35],"YlGnBu")[1],"max")
        self.assertIn("divergence",product_palette("mfc925",[-12,0,12],"RdBu_r")[2])
        self.assertIn("unstable",product_palette("li",[-15,0,15],"RdBu")[2])
        self.assertEqual(colorbar_ticks(PRESSURE)[-1],1020)
        np.testing.assert_array_equal(product_palette("mslp",PRESSURE,"RdBu_r")[0].colors,product_palette("PMSL",PRESSURE,"RdBu_r")[0].colors)

    def test_single_panel_geometry(self):
        for domain in DOMAINS:
            cm,ext,_=product_palette("rain",RAIN,"YlGnBu")
            fig,axes,norm=figure(1,"Accumulated rainfall (6 h)",domain,0,datetime(2026,12,5,tzinfo=timezone.utc),"NOAA/NCEP, ECMWF, DWD | model-specific initialization shown","mm",RAIN,cm,extend=ext,product="rain")
            try:
                ax=axes[0];b=DOMAINS[domain]
                ax.set_xlim(b[:2]);ax.set_ylim(b[2:]);ax.set_aspect("equal")
                raster(ax,np.linspace(b[0],b[1],3),np.linspace(b[2],b[3],3),np.array([[0,.1,1],[2,np.nan,20],[50,100,150]]),norm,cm)
                ax.set_title("GFS 0.25° · Init 05 00Z · H+6",fontsize=10)
                fig.canvas.draw()
                self.assertGreater(ax.get_position().width,.80)
                self.assertGreater(fig.axes[1].get_position().height,.02)
                self.assertEqual(fig.axes[1].get_xticklabels()[-1].get_text(),"≥150")
                self.assertEqual(fig.axes[1].get_xlabel(),"mm")
                self.assertIn("Missing / masked",[t.get_text() for t in fig.legends[0].get_texts()])
                renderer=fig.canvas.get_renderer()
                for artist in [fig._suptitle,ax.title,*fig.texts,*fig.axes[1].get_xticklabels()]:
                    box=artist.get_window_extent(renderer)
                    self.assertGreaterEqual(box.x0,-1);self.assertLessEqual(box.x1,fig.bbox.width+1)
                    self.assertGreaterEqual(box.y0,-1);self.assertLessEqual(box.y1,fig.bbox.height+1)
            finally:plt.close(fig)

    @unittest.skipUnless(os.environ.get("TITAN_REAL_RENDER_TEST")=="1","requires pinned production runtime")
    def test_real_renderer(self):
        from pilot_full_spatial_render import render,SPECS,SPATIAL_DPI
        for product,(_,_,levels,default) in SPECS.items():
            cm,_,_=product_palette(product,levels,default)
            self.assertEqual(cm.N,len(levels)-1)
            np.testing.assert_allclose(cm(np.ma.masked),to_rgba(MISSING))
        t="2026-12-05T06:00:00+00:00";init="2026-12-05T00:00:00+00:00"
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp);f=d/"synthetic.npz";x,y=np.meshgrid(np.linspace(0,1,89),np.linspace(0,1,61));a=x+y
            rain=75*a;rain[25:29,43:48]=np.nan
            np.savez(f,rain=rain,wind925=18*a,u925=np.ones_like(a)*8,v925=3*np.sin(a),rh850=55*a,mslp=990+15*a,PMSL=990+15*a,li=-15+15*a,cin=-200*a,refc=-20+50*a)
            for p in ("rain","wind925","rh850","mslp","PMSL","li","cin","refc"):
                model="icon" if p=="PMSL" else "gfs"
                r=render(d,p,t,(init,t) if p=="rain" else (),[(model,init,{"lead":6,"dx":.25,"sha256":"synthetic"},f)],"kolaka")
                with Image.open(d/r["file"]) as im:
                    self.assertEqual(im.format,"WEBP")
                    self.assertEqual(im.size,(int(5.9*SPATIAL_DPI),int(7.55*SPATIAL_DPI)))
                    self.assertGreaterEqual(im.width,640);self.assertGreaterEqual(im.height,825)
                self.assertGreater(r["bytes"],1000)

if __name__=="__main__":unittest.main()
