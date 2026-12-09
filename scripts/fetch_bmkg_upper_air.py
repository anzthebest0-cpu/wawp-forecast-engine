"""Discover public BMKG upper-air charts; publish only a small latest catalog."""
import argparse
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
import time

BASE="https://web-aviation.bmkg.go.id"
GROUPS=("rason","parameter","stability","turbulence","icing","wind")
FILENAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.png\Z")
UTC=timezone.utc

class Catalog(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active=False
        self.options=[]
        self.text=[]
        self.skip=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ("script","style"):self.skip+=1
        if tag=="select":self.active=a.get("id")=="imageSelect"
        if self.active and tag=="option":
            value=a.get("value") or ""
            if FILENAME.fullmatch(value) and ".." not in value:self.options.append(value)
    def handle_endtag(self,tag):
        if tag=="select":self.active=False
        if tag in ("script","style"):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.text.append(data.strip())

def parse(html,now):
    parser=Catalog();parser.feed(html)
    dates=set(re.findall(r"Tanggal\s+data\s*:\s*(\d{8})\b"," ".join(parser.text),re.I))
    if len(dates)!=1:raise ValueError("Missing or ambiguous provider date")
    date=dates.pop()
    day=datetime.strptime(date,"%d%m%Y").date()
    age=(now.astimezone(UTC).date()-day).days
    if not 0<=age<=2:raise ValueError("Provider date outside recent window")
    names=sorted(set(parser.options))
    if not names or len(names)>600:raise ValueError("Empty or oversized catalog")
    return {"date":date,"products":names}

def fetch(group,timeout):
    url=BASE+"/web/upper_air.php?group="+group
    with urlopen(Request(url,headers={"User-Agent":"TITAN upper-air public catalog/1.0","Accept":"text/html","Cache-Control":"no-cache"}),timeout=timeout) as response:
        if urlsplit(response.geturl()).hostname!="web-aviation.bmkg.go.id":raise ValueError("Unexpected host")
        raw=response.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise ValueError("Oversized HTML")
        return raw.decode("utf-8",errors="replace")

def build(now=None,request=fetch):
    now=now or datetime.now(UTC)
    report={"schema":"titan-bmkg-upper-air-v1","source":BASE+"/web/upper_air.php","retrieved_utc":now.isoformat(),"groups":{},"unavailable":[]}
    end=time.monotonic()+65
    for group in GROUPS:
        try:
            remaining=end-time.monotonic()
            if remaining<=0:raise ValueError("Catalog time budget exceeded")
            report["groups"][group]=parse(request(group,min(10,remaining)),now)
        except Exception as error:
            report["unavailable"].append(group)
            print("BMKG_UPPER_AIR_UNAVAILABLE",group,type(error).__name__,str(error)[:100],flush=True)
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument("output");args=p.parse_args()
    target=Path(args.output);target.parent.mkdir(parents=True,exist_ok=True)
    report=build();tmp=target.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,separators=(",",":")));tmp.replace(target)
    print("BMKG_UPPER_AIR_CATALOG",json.dumps({g:{"date":v["date"],"count":len(v["products"])} for g,v in report["groups"].items()}),target.stat().st_size,flush=True)
if __name__=="__main__":main()
