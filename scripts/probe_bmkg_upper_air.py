"""Read-only public source inspection; never assume an HTTP 200 is current data."""
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.parse import urljoin,urlsplit
from datetime import datetime,timezone
import json

BASE="https://web-aviation.bmkg.go.id"
class Inspect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.options=[];self.images=[];self.forms=[];self.selects=[];self.scripts=[];self.text=[]
        self.current=None;self.in_script=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="select":self.selects.append({k:a.get(k) for k in ("id","name")})
        if tag=="option":self.current={"value":a.get("value"),"selected":"selected" in a,"label":""}
        if tag=="img":self.images.append({k:a.get(k) for k in ("src","data-src","alt","id")})
        if tag=="form":self.forms.append({k:a.get(k) for k in ("action","method","id")})
        if tag=="script":
            self.in_script=True
            if a.get("src"):self.scripts.append(a["src"])
    def handle_endtag(self,tag):
        if tag=="option" and self.current is not None:
            self.options.append(self.current);self.current=None
        if tag=="script":self.in_script=False
    def handle_data(self,data):
        if self.current is not None:self.current["label"]+=data.strip()
        if not self.in_script and data.strip():self.text.append(data.strip())

def inspect(path):
    url=BASE+path
    with urlopen(Request(url,headers={"User-Agent":"TITAN public upper-air availability audit/1.0","Accept":"text/html","Cache-Control":"no-cache"}),timeout=20) as response:
        if urlsplit(response.geturl()).hostname!="web-aviation.bmkg.go.id":raise ValueError("Unexpected host")
        raw=response.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise ValueError("HTML cap exceeded")
        parser=Inspect();parser.feed(raw.decode("utf-8",errors="replace"))
        text=" ".join(parser.text)
        needles=("No data available","Showing data for","Upper Air Images","Data Rason","Layer Control")
        snippets={k:text[max(0,text.lower().find(k.lower())-20):text.lower().find(k.lower())+len(k)+90] for k in needles if k.lower() in text.lower()}
        return {"url":response.geturl(),"http":response.status,"headers":{k:response.headers.get(k) for k in ("Date","Last-Modified","X-Frame-Options","Content-Security-Policy")},"selects":parser.selects,"options":parser.options[:100],"forms":parser.forms[:12],"images":parser.images[:40],"scripts":parser.scripts[:30],"snippets":snippets,"note":"HTML inspection only; JS-loaded products and image validity not established."}
if __name__=="__main__":
    for path in ("/web/upper_air.php","/maps"):
        try:print("UPPER_AIR_AUDIT",json.dumps({"checked_utc":datetime.now(timezone.utc).isoformat(),**inspect(path)},ensure_ascii=True),flush=True)
        except Exception as e:print("UPPER_AIR_UNAVAILABLE",path,type(e).__name__,str(e)[:160],flush=True)
