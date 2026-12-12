"""Research-only spherical grid operators, ascending axes and common paired masks."""
import numpy as np
R=6371000.
def canonical(lat,lon,values):
    lat=np.asarray(lat);lon=np.asarray(lon);v=np.asarray(values)
    if lat.ndim!=1 or lat.shape!=lon.shape or v.shape!=lat.shape:raise ValueError("coordinate shape")
    yy=np.unique(lat);xx=np.unique(lon);order=np.lexsort((lon,lat))
    if len(yy)*len(xx)!=len(lat) or len(yy)<3 or len(xx)<3:raise ValueError("incomplete rectangular grid")
    if not np.array_equal(lat[order],np.repeat(yy,len(xx))) or not np.array_equal(lon[order],np.tile(xx,len(yy))):raise ValueError("duplicate or missing grid node")
    return yy,xx,v[order].reshape(len(yy),len(xx))
def convergence(u,v,lat,lon,valid=None):
    u=np.asarray(u,dtype=float);v=np.asarray(v,dtype=float);lat=np.asarray(lat,float);lon=np.asarray(lon,float)
    if u.shape!=v.shape or u.shape!=(len(lat),len(lon)) or len(lat)<3 or len(lon)<3:raise ValueError("grid shape")
    dphi=np.diff(np.deg2rad(lat));dlambda=np.diff(np.deg2rad(lon))
    if min(dphi)<=0 or min(dlambda)<=0 or not np.allclose(dphi,dphi[0]) or not np.allclose(dlambda,dlambda[0]):raise ValueError("axes must be ascending regular")
    ok=np.isfinite(u)&np.isfinite(v)
    if valid is not None:ok &= np.asarray(valid,dtype=bool)
    u=np.where(ok,u,np.nan);v=np.where(ok,v,np.nan)
    cos=np.cos(np.deg2rad(lat))[:,None]
    a=-( (u[1:-1,2:]-u[1:-1,:-2])/(2*dlambda[0]) + ((v*cos)[2:,1:-1]-(v*cos)[:-2,1:-1])/(2*dphi[0]) )/(R*cos[1:-1])
    return np.where(ok[1:-1,1:-1],a,np.nan)
def paired_mean(e,c,lat,domain=None):
    e=np.asarray(e,float);c=np.asarray(c,float);lat=np.asarray(lat,float)
    if e.shape!=c.shape or e.ndim!=2 or e.shape[0]!=len(lat):raise ValueError("pair shape")
    valid=np.isfinite(e)&np.isfinite(c)
    if domain is not None:valid &= np.asarray(domain,bool)
    weights=np.broadcast_to(np.cos(np.deg2rad(lat))[:,None],e.shape)
    if not valid.any():return None,None,0
    w=weights[valid];return float(np.average(e[valid],weights=w)),float(np.average(c[valid],weights=w)),int(valid.sum())
