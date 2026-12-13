"""Public-only archive index feasibility: fixed dates, no station data or bulk transfer."""
import json,re,sys,urllib.request,urllib.error
from pathlib import Path
def get(url,cap):
    req=urllib.request.Request(url,headers={"User-Agent":"WAWP research archive index probe/1.0"})
    try:
        with urllib.request.urlopen(req,timeout=25) as r:
            b=r.read(cap+1)
            if len(b)>cap:return dict(status="cap_exceeded",http=r.status),None
            return dict(status="ok",http=r.status,bytes=len(b)),b
    except urllib.error.HTTPError as e:return dict(status="http_error",http=e.code),None
    except Exception:return dict(status="transport_error"),None
def main():
    out=Path(sys.argv[1]);rows=[]
    for date in ("20231215","20241215","20251215","20260115","20260215","20260615"):
        for lead in (12,18):
            u=f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{date}/00/atmos/gfs.t00z.pgrb2.0p25.f{lead:03d}.idx"
            s,b=get(u,200000)
            # Inventory only. Record accumulation labels and byte-span availability,
            # not forecasts. Full decode, native period and point extraction remain untested.
            labels=[];spans=[]
            if b:
                lines=b.decode("utf-8",errors="replace").splitlines()
                for j,line in enumerate(lines[:-1]):
                    p=line.split(":");n=lines[j+1].split(":")
                    if len(p)>=6 and p[3]=="APCP" and p[4]=="surface" and p[1].isdigit() and len(n)>1 and n[1].isdigit():
                        labels.append(p[5]);spans.append(int(n[1])-int(p[1]))
            rows.append(dict(source="noaa_gfs_aws",init_date=date,lead_h=lead,**s,apcp_labels=labels,apcp_message_bytes=spans))
    for date in ("2024-12-15","2025-12-15","2026-01-15"):
        # Public point at published airport reference coordinates, no observation data.
        u="https://single-runs-api.open-meteo.com/v1/forecast?latitude=-4.34499&longitude=121.52218&models=ecmwf_ifs&hourly=precipitation&forecast_days=2&timezone=GMT&run="+date+"T00:00"
        s,b=get(u,100000);info={}
        if b:
            try:
                x=json.loads(b);h=x.get("hourly",{});t=h.get("time",[]);v=h.get("precipitation",[])
                info=dict(returned_hours=len(t),numeric_hours=sum(type(a) in (int,float) for a in v),unit=x.get("hourly_units",{}).get("precipitation"),first_matches_init=bool(t and t[0]==date+"T00:00"),api_error=bool(x.get("error")))
            except Exception:info=dict(invalid_json=True)
        rows.append(dict(source="open_meteo_ifs9",init_date=date,**s,**info))
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(schema="wawp-public-archive-probe-v1",scope="12 public indexes and 3 bounded public point requests; no station inputs or persistent forecast values",results=rows,limitations=["Index presence is not successful GRIB decode","IFS earlier runs may be hindcasts, not historical dissemination","No storage or large acquisition approved"]),indent=2)+"\n")
if __name__=="__main__":main()
