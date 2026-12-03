"""Probe two public archived-run sources; no credentials, no station labels."""
import requests,json
from pathlib import Path

OUT=Path('out');OUT.mkdir(exist_ok=True)
s=requests.Session();results=[]
for day in ['20250101','20260401']:
    url=f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{day}/00/atmos/gfs.t00z.pgrb2.0p25.f009'
    try:
        r=s.get(url+'.idx',timeout=30);data={'source':'native GFS','url':url,'status':r.status_code};r.raise_for_status();(OUT/f'GFS_{day}.idx').write_text(r.text)
        data['message_count']=len(r.text.splitlines());lines=r.text.splitlines();pairs=[]
        for i,line in enumerate(lines[:-1]):
            if any(k in line for k in [':UGRD:850 mb:',':VGRD:850 mb:',':RH:850 mb:',':TMP:850 mb:',':RH:700 mb:',':PWAT:entire atmosphere',':CAPE:surface:',':APCP:surface:',':PRES:surface:']):
                a=int(line.split(':')[1]);b=int(lines[i+1].split(':')[1])-1;pairs.append((line,a,b))
        data['selected']=[p[0] for p in pairs];data['selected_bytes']=sum(b-a+1 for _,a,b in pairs)
        row,a,b=pairs[0];q=s.get(url,headers={'Range':f'bytes={a}-{b}'},timeout=40);data['range_status']=q.status_code;data['range_bytes']=len(q.content);data['content_range']=q.headers.get('Content-Range');assert q.status_code==206 and len(q.content)==b-a+1 and q.content[:4]==b'GRIB';(OUT/f'GFS_{day}.grib2').write_bytes(q.content)
    except Exception as e:data['error']=repr(e)
    results.append(data)
for model in ['ecmwf_ifs','ecmwf_ifs025','gfs_global']:
    for date in ['2025-01-01','2026-05-01']:
        params={'latitude':'-4.338158,-4.338158,-4.338158,-4.088158,-4.588158','longitude':'121.524047,121.274047,121.774047,121.524047,121.524047','models':model,'run':date+'T00:00','hourly':'precipitation,cape,temperature_850hPa,relative_humidity_850hPa,relative_humidity_700hPa,wind_speed_850hPa,wind_direction_850hPa,surface_pressure','forecast_hours':31,'timezone':'UTC','wind_speed_unit':'ms'}
        data={'source':model,'run':date}
        try:
            r=s.get('https://single-runs-api.open-meteo.com/v1/forecast',params=params,timeout=40); data['status']=r.status_code;data['bytes']=len(r.content);(OUT/f'{model}_{date}.json').write_bytes(r.content);r.raise_for_status();v=r.json();data['locations']=len(v) if isinstance(v,list) else 1;v=v if isinstance(v,list) else [v];data['counts']=[{k:sum(x is not None for x in vs) for k,vs in a['hourly'].items()} for a in v];data['grid']=[[a['latitude'],a['longitude'],a.get('elevation')] for a in v]
        except Exception as e:data['error']=repr(e);data['message']=r.text[:350] if 'r' in locals() else None
        results.append(data)
(OUT/'probe.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
