"""Private, bounded R2 pilot. AWS CLI v2 transport; never overwrite or delete."""
import hashlib,json,os,re,subprocess
from pathlib import Path

BUCKET="titan-numerical-archive"
PREFIX="spatial-numerical-v1/"
CAP=1_000_000_000
MAX_OBJECT=200_000_000
NAME=re.compile(r"model-(gfs|ifs-025|ifs-010|aifs-025|icon)-[0-9a-f]{64}\.zip|(?:generation|verified)-[0-9]+\.json")
ENDPOINT="https://8164c3ae90023957d057f8b529ea84ac.r2.cloudflarestorage.com"
def require(ok,message):
    if not ok:raise ValueError(message)
def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
class R2Error(ValueError):
    def __init__(self,code):self.code=code;super().__init__("R2 request failed: "+code)
def aws(operation,args):
    env=dict(os.environ)
    require(env.get("TITAN_R2_ENDPOINT")==ENDPOINT,"Unexpected R2 endpoint")
    for source,target in (("TITAN_R2_ACCESS_KEY_ID","AWS_ACCESS_KEY_ID"),("TITAN_R2_SECRET_ACCESS_KEY","AWS_SECRET_ACCESS_KEY")):
        require(bool(env.get(source)),"Missing R2 credential")
        env[target]=env[source]
    for name in ("AWS_SESSION_TOKEN","AWS_SECURITY_TOKEN","AWS_PROFILE","AWS_DEFAULT_PROFILE","AWS_ENDPOINT_URL","AWS_ENDPOINT_URL_S3"):
        env.pop(name,None)
    env.update(AWS_CONFIG_FILE=os.devnull,AWS_SHARED_CREDENTIALS_FILE=os.devnull,AWS_EC2_METADATA_DISABLED="true",AWS_RETRY_MODE="standard",AWS_MAX_ATTEMPTS="3",AWS_REQUEST_CHECKSUM_CALCULATION="WHEN_REQUIRED",AWS_RESPONSE_CHECKSUM_VALIDATION="WHEN_REQUIRED",AWS_PAGER="")
    p=subprocess.run(["aws","--no-cli-pager","--no-cli-auto-prompt","--endpoint-url",ENDPOINT,"--region","auto","--output","json","--cli-connect-timeout","15","--cli-read-timeout","120","s3api",operation,"--bucket",BUCKET,*map(str,args)],env=env,capture_output=True,text=True,timeout=360)
    if p.returncode:
        # Do not print raw stderr, which can include request details.
        m=re.search(r"An error occurred \(([A-Za-z0-9_]+)\)",p.stderr)
        raise R2Error(m.group(1) if m else "transport_or_cli_error")
    return json.loads(p.stdout) if p.stdout.strip() else {}
def key(name):
    require(isinstance(name,str) and NAME.fullmatch(name),"Unexpected archive name")
    return PREFIX+name
class R2Archive:
    def __init__(self,call=aws,cap=CAP):
        require(type(cap) is int and CAP<=cap<=4_000_000_000,"Invalid archive cap")
        self.call=call;self.calls=0;self.cap=cap
    def request(self,op,*args):
        self.calls+=1;return self.call(op,args)
    def inventory(self):
        r=self.request("list-objects-v2","--no-paginate")
        require(not r.get("IsTruncated",False),"Pilot inventory exceeds one page")
        result={}
        for item in r.get("Contents",[]):
            k=item["Key"];size=item["Size"]
            require(k not in result and type(size) is int and size>=0,"Invalid bucket inventory")
            result[k]=size
        return result
    def ensure_capacity(self,paths):
        a=self.inventory();needed=0
        for p in paths:
            k=key(p.name);size=p.stat().st_size
            require(0<size<=MAX_OBJECT,"Object exceeds pilot limit")
            if k in a:require(a[k]==size,"Existing object size differs")
            else:needed+=size
        require(sum(a.values())+needed<=self.cap,"Pilot storage cap exceeded")
        return sum(a.values()),needed
    def read(self,name,dest,size,expected):
        k=key(name);require(0<size<=MAX_OBJECT and re.fullmatch(r"[0-9a-f]{64}",expected),"Invalid readback expectation")
        require(not dest.exists(),"Readback destination exists")
        meta=self.request("head-object","--key",k)
        require(meta["ContentLength"]==size,"R2 metadata size differs")
        result=self.request("get-object","--key",k,str(dest))
        require(result["ContentLength"]==size and dest.stat().st_size==size and digest(dest)==expected,"R2 independent SHA256 readback differs")
    def put_verified(self,path,back):
        k=key(path.name);size=path.stat().st_size;sha=digest(path)
        self.ensure_capacity([path])
        reused=False
        try:
            self.request("put-object","--key",k,"--body",str(path),"--if-none-match","*","--content-type","application/json" if path.suffix==".json" else "application/zip")
        except R2Error as e:
            if e.code not in ("PreconditionFailed","412"):raise
            reused=True
        self.read(path.name,back,size,sha)
        return {"name":path.name,"key":k,"bytes":size,"sha256":sha,"reused":reused}
