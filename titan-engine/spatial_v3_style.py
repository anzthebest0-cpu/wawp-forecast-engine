"""Shared cartography for fixed-cycle experimental spatial maps."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
from matplotlib import patheffects
from textwrap import fill
from datetime import timedelta
DOMAINS={"regional":(110,132,-10,5),"sulawesi":(119,128,-8,0),"kolaka":(120.5,123.5,-6,-3)}
MISSING="#c9cdd1"
DIAGNOSTIC="#7350a6"

def product_palette(product,levels,default):
    """Display only: preserve every numeric boundary and the native QC mask."""
    n=len(levels)-1
    name,lo,hi,extend=default,.08,.95,"both"
    note=""
    if product=="rain":name,lo,hi,extend="PuBu",.23,.99,"max"
    elif product.startswith("wind"):name,extend="YlOrBr","max"
    elif product.startswith("rh"):name="GnBu";note="Purple: RH ≥100% or <0% (diagnostic; native QC unchanged)"
    elif product in ("pwv","TQV"):name="YlGn"
    elif product.startswith("flux"):name,extend="YlGn","max"
    elif product in ("cape","mucape","CAPE_ML","gust_1h","gust_instant","shear"):extend="max"
    elif product=="cin":extend="min";note="More negative = stronger inhibition"
    elif product.startswith("mfc"):note="Negative: divergence  |  Positive: convergence"
    elif product in ("li","si"):note="Negative: unstable  |  Positive: stable"
    elif product in ("mslp","PMSL"):lo,hi=.22,.78
    elif product=="refc":name="magma_r";note="Simulated reflectivity, not observed radar"
    cm=plt.get_cmap(name)
    colors=cm(np.linspace(lo,hi,n))
    if product=="rain":colors[:]=[matplotlib.colors.to_rgba("#f3f3ef"),*cm(np.linspace(lo,hi,n-1))]
    if product.startswith("mfc") or product in ("li","si"):
        # Centre the diverging palette on the actual zero boundary, even if
        # the negative and positive sides have unequal numbers of bins.
        split=list(levels).index(0)
        colors[:split]=cm(np.linspace(.08,.44,split))
        colors[split:]=cm(np.linspace(.56,.95,n-split))
    if product.startswith("rh"):colors[-1]=matplotlib.colors.to_rgba(DIAGNOSTIC)
    result=ListedColormap(colors,name=f"titan_{product}")
    result.set_bad(MISSING)
    result.set_under("#a34996" if product.startswith("rh") else colors[0] if extend=="max" else cm(0.0))
    result.set_over("#54216b" if product.startswith("rh") else "#032649" if product=="rain" else colors[-1] if extend=="min" else cm(1.0))
    return result,extend,note

def colorbar_ticks(levels):
    # Preserve endpoints even when intermediate labels need to be thinned.
    return list(levels) if len(levels)<=13 else list(dict.fromkeys([*levels[::2],levels[-1]]))

def _single_figure(title,domain,init,source,unit,levels,cmap,extend,note):
    b=DOMAINS[domain];ratio=(b[1]-b[0])/(b[3]-b[2])
    height=4.9;width=height*ratio;fw=width+1.0;fh=height+2.65
    fig=plt.figure(figsize=(fw,fh))
    ax=fig.add_axes([.66/fw,1.78/fh,width/fw,height/fh])
    fig.suptitle(fill(title,width=max(42,int(fw*9)))+f"\n{domain.capitalize()} | Valid {init:%d %b %Y %HZ}",fontsize=13,weight="semibold",y=.985)
    norm=BoundaryNorm(levels,cmap.N)
    ticks=colorbar_ticks(levels)
    cax=fig.add_axes([.66/fw,1.20/fh,width/fw,.19/fh])
    cb=fig.colorbar(plt.cm.ScalarMappable(norm=norm,cmap=cmap),cax=cax,orientation="horizontal",extend=extend,ticks=ticks,spacing="uniform")
    labels=[f"{v:g}" for v in ticks]
    if extend in ("max","both"):labels[-1]="≥"+labels[-1]
    cb.set_ticks(ticks,labels=labels)
    cb.ax.tick_params(labelsize=10,length=3,pad=2)
    cb.set_label(unit,fontsize=11,labelpad=3)
    if note:fig.text(.5,.64/fh,note,ha="center",fontsize=8.5,color="#253440")
    fig.legend(handles=[Patch(facecolor=MISSING,edgecolor="#68717b",label="Missing / masked")],loc="lower left",bbox_to_anchor=(.61/fw,.31/fh),frameon=False,fontsize=8.5,handlelength=1.2,borderaxespad=0)
    if extend in ("min","both"):fig.text((.66+width)/fw,.35/fh,f"Left triangle: <{levels[0]:g}",ha="right",fontsize=8.5,color="#253440")
    fig.text(.5,.035/fh,source+"\nFixed-cycle research guidance; not an official forecast",ha="center",va="bottom",fontsize=8,color="#46596a")
    return fig,[ax],norm

def figure(n,title,domain,lead,init,source,unit,levels,cmap,extend="both",product=None):
    if n==1 and product is not None:
        _,_,note=product_palette(product,levels,cmap)
        return _single_figure(title,domain,init,source,unit,levels,cmap,extend,note)
    cols=2 if n>1 else 1;rows=(n+cols-1)//cols
    fig,axs=plt.subplots(rows,cols,figsize=(13.5 if cols==2 else 9.5,5.4*rows+1.5),squeeze=False)
    fig.subplots_adjust(left=.08,right=.96,bottom=.17/rows,top=.86 if rows==1 else .91,hspace=.28,wspace=.20)
    valid=init+timedelta(hours=lead)
    fig.suptitle(title+"\n"+domain.capitalize()+f" | Init {init:%d %b %Y %HZ} | H+{lead} | Valid {valid:%d %b %Y %HZ}",fontsize=14,weight="semibold",y=.98)
    fig.text(.5,.025,source+" | Fixed-cycle research guidance; not an official forecast",ha="center",fontsize=8,color="#46596a")
    axes=list(axs.flat)
    for ax in axes[n:]:ax.set_visible(False)
    norm=BoundaryNorm(levels,plt.get_cmap(cmap).N,extend=extend if product is None else "neither")
    scalar=plt.cm.ScalarMappable(norm=norm,cmap=cmap)
    cb=fig.colorbar(scalar,ax=axes[:n],orientation="horizontal",fraction=.035,pad=.09,aspect=45,extend=extend,ticks=levels if len(levels)<=13 else levels[::2])
    cb.set_label(unit,fontsize=10);cb.ax.tick_params(labelsize=8)
    return fig,axes[:n],norm
def base(ax,domain):
    from mpl_toolkits.basemap import Basemap
    b=DOMAINS[domain]
    m=Basemap(projection="cyl",llcrnrlon=b[0],urcrnrlon=b[1],llcrnrlat=b[2],urcrnrlat=b[3],resolution="i",ax=ax)
    ax.set_facecolor(MISSING)
    return m
def finish(ax,m,domain):
    b=DOMAINS[domain];step={"regional":5,"sulawesi":2,"kolaka":1}[domain]
    halo=[patheffects.Stroke(linewidth=1.7,foreground="white"),patheffects.Normal()]
    m.drawcoastlines(linewidth=.75,color="#253440").set_path_effects(halo)
    m.drawcountries(linewidth=.5,color="#526372").set_path_effects(halo)
    m.drawparallels(np.arange(-10,6,step),labels=[1,0,0,0],fontsize=9,linewidth=.3,color="#72808a")
    m.drawmeridians(np.arange(110,133,step),labels=[0,0,0,1],fontsize=9,linewidth=.3,color="#72808a")
    ax.plot(121.525,-4.338,marker="*",color="#111827",markeredgecolor="white",markeredgewidth=.9,ms=11,zorder=9)
    ax.annotate("WAWP",(121.525,-4.338),xytext=(6,5),textcoords="offset points",fontsize=10,weight="bold",zorder=10,bbox=dict(facecolor="white",alpha=.9,edgecolor="none",pad=1.5))
    ax.set_xlim(b[:2]);ax.set_ylim(b[2:]);ax.set_aspect("equal",adjustable="box")
def raster(ax,x,y,a,norm,cmap):
    return ax.pcolormesh(x,y,np.ma.masked_invalid(a),shading="nearest",cmap=cmap,norm=norm,rasterized=True)
def save(fig,path,dpi=135):
    fig.savefig(path,dpi=dpi,facecolor="white");plt.close(fig)

