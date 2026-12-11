"""5R4A: bounded public archive probe, no AWOS or operational inputs.
Inspect GFS inventories and Himawari B13 object listings; no full payloads.
"""
from __future__ import annotations
import argparse,datetime as dt,json,re,urllib.request as u,urllib.parse as p,urllib.error as err
import xml.etree.ElementTree as ET
from pathlib import Path
DATES=("20250115","20250415","20250715","20251015","20251115","20260115","20260415","20260715","20261015","20261115")
GFS="https://noaa-gfs-bdp-pds.s3.amazonaws.com"
SAT=("noaa-himawari9","noaa-himawari8")
LIMIT=2_000_000
FIELDS=[(v,f"{lev} mb") for lev in (925,850,700,500) for v in ("UGRD","VGRD","RH","SPFH","TMP","HGT")]+[
    ("PRMSL","mean sea level"),("PWAT","entire atmosphere (considered as a single layer)"),("CAPE","surface"),("CIN","surface")]
def request(url,limit=LIMIT,byte_range=None):
    h={"User-Agent":"WAWP-TITAN research archive feasibility/1.0"}
    if byte_range:h["Range"]=byte_range
    with u.urlopen(u.Request(url,headers=h),timeout=25) as r:
        if byte_range and r.status!=206:raise ValueError("range not honored")
        data=r.read(limit+1)
        if len(data)>limit:raise ValueError("response cap exceeded")
        return data,dict(r.headers),r.status

def parse_index(raw):
    out=[]
    for line in raw.decode("utf-8").splitlines():
        a=line.split(":")
        if len(a)>=6 and a[1].isdigit():out.append((int(a[1]),a[3],a[4],a[5]))
    if not out or any(a[0]>=b[0] for a,b in zip(out,out[1:])):raise ValueError("invalid GFS offsets")
    return out

def inventory(raw):
    rows=parse_index(raw);fields={}
    for v,l in FIELDS:
        ix=[i for i,r in enumerate(rows) if r[1]==v and r[2]==l]
        if ix:
            sizes=[rows[i+1][0]-rows[i][0] for i in ix if i+1<len(rows)]
            fields[v+"|"+l]={"messages":len(ix),"known_message_bytes":sum(sizes),"last_message_size_unknown":len(sizes)!=len(ix)}
    return rows,fields

def gfs(date,lead):
    stem=f"{GFS}/gfs.{date}/00/atmos/gfs.t00z.pgrb2.0p25.f{lead:03d}"
    raw,_,_=request(stem+".idx");rows,fields=inventory(raw)
    target=next((r for r in rows if r[1]=="UGRD" and r[2]=="850 mb"),None)
    probe=None
    if target:
        off=target[0];b,h,status=request(stem,16,f"bytes={off}-{off+15}")
        probe={"status":status,"grib_header":len(b)==16 and b[:4]==b"GRIB" and b[7]==2,
               "content_range":h.get("Content-Range") or h.get("content-range"),
               "declared_message_bytes":int.from_bytes(b[8:16],"big") if len(b)==16 else None}
    return {"date":date,"cycle_utc":"00","lead_h":lead,"index_bytes":len(raw),"index_messages":len(rows),
            "fields":fields,"known_selected_global_message_bytes":sum(v["known_message_bytes"] for v in fields.values()),"range_probe":probe}

def parse_listing(raw):
    root=ET.fromstring(raw);ns={"s":"http://s3.amazonaws.com/doc/2006-03-01/"}
    rows=[]
    for c in root.findall("s:Contents",ns):
        k=c.findtext("s:Key",namespaces=ns);size=int(c.findtext("s:Size",namespaces=ns))
        if re.search(r"_B13_.*_S\d{4}\.DAT\.bz2$",k):rows.append((k,size))
    return rows,root.findtext("s:IsTruncated",namespaces=ns)=="true"

def sat(date,clock,bucket):
    prefix=f"AHI-L1b-FLDK/{date[:4]}/{date[4:6]}/{date[6:8]}/{clock}/"
    base=f"https://{bucket}.s3.amazonaws.com"
    raw,_,_=request(base+"/?"+p.urlencode({"list-type":"2","prefix":prefix,"max-keys":1000}))
    rows,truncated=parse_listing(raw)
    seg=sorted({re.search(r"_S(\d{4})\.DAT\.bz2$",k)[1] for k,_ in rows})
    probe=None
    if rows:
        b,h,status=request(base+"/"+p.quote(rows[0][0],safe="/"),4,"bytes=0-3")
        probe={"status":status,"bzip2_header":b[:3]==b"BZh","bytes_read":len(b)}
    return {"date":date,"clock_utc":clock,"bucket":bucket,"prefix":prefix,"listing_bytes":len(raw),"truncated":truncated,
            "band13_segments":seg,"band13_objects":len(rows),"compressed_full_band_bytes":sum(n for k,n in rows),"range_probe":probe}

def safe(fn,*args):
    try:return fn(*args)
    except err.HTTPError as e:return {"arguments":list(args),"http_status":e.code,"error_type":"HTTPError"}
    except (OSError,ValueError,ET.ParseError) as e:return {"arguments":list(args),"error_type":type(e).__name__}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);a=ap.parse_args()
    g=[];s=[]
    for date in DATES:
        for lead in (6,12):
            r=safe(gfs,date,lead);g.append(r);print(json.dumps({"gfs":r},allow_nan=False),flush=True)
        # Same fixed timestamps in both archives; alternate satellite only if
        # no B13 objects returned or probe failed, no event-based selection.
        for clock in ("0600","1200"):
            for bucket in SAT:
                r=safe(sat,date,clock,bucket);s.append(r);print(json.dumps({"himawari":r},allow_nan=False),flush=True)
                if r.get("band13_objects",0)>0 and not r.get("truncated"):break
    result={"schema":"wawp-phase5r4a-public-archive-probe-v1","status":"metadata_only_no_promotion","gfs":g,"himawari":s,
            "notes":["Fixed non-event sample dates; public unsigned HTTPS only. GFS .idx and 16-byte GRIB header range; Himawari listing and 4-byte compressed header range. No full numerical decoding or region extraction.",
                     "GFS selected message sizes are global compressed GRIB bytes, not regional output size. Himawari B13 segment sizes are compressed full-band bytes; required segments for Kolaka not yet determined.",
                     "Availability on sampled dates is not continuous coverage or historical receipt proof. Forecast cycle availability assumptions and observation publication latency require separate treatment.",
                     "No AWOS data, private storage, forecast fitting or operational changes. A failed provider probe is reported, not substituted with invented data."]}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"schema":result["schema"],"gfs_probes":len(g),"gfs_indexes":sum("fields" in r for r in g),"gfs_valid_range_headers":sum(bool((r.get("range_probe") or {}).get("grib_header")) for r in g),
                      "himawari_probes":len(s),"himawari_nonempty":sum(r.get("band13_objects",0)>0 for r in s),"himawari_valid_range_headers":sum(bool((r.get("range_probe") or {}).get("bzip2_header")) for r in s)}),flush=True)
if __name__=="__main__":main()
