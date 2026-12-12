"""R3 synthetic-only statistical framework. No archive/network access."""
from __future__ import annotations
import argparse,collections as co,hashlib,hmac,itertools,json,math,os,re,tempfile
from pathlib import Path
import numpy as np
FEATURES=("bt_p10_50km_Aminus30_K","bt_p10_50km_delta_Aminus90_to_Aminus30_K","q700_coastal_gkg","thetae_delta_A_to_Aplus30_K")
DIRECTION=(-1,-1,1,-1)
HEX=re.compile(r"[0-9a-f]{64}")
COUNTS={"pilot_6":6,"locked_18":18}
def opaque(key,domain,value):
    if not isinstance(key,bytes) or len(key)<32:raise ValueError("HMAC key must be at least 32 bytes")
    return hmac.new(key,(domain+"|"+value).encode(),hashlib.sha256).hexdigest()
def validate(rows,synthetic=True):
    if not synthetic:raise ValueError("R3 is synthetic-only; real analysis not authorized")
    if len(rows)!=24:raise ValueError("expected all 24 rows, including missing metrics")
    counts=co.Counter();seen=set();month_year={}
    for r in rows:
        if set(r)!={"pair_id","cohort","month_id","year","provenance","features","synthetic"} or r["synthetic"] is not True:raise ValueError("row schema or synthetic marker")
        if not HEX.fullmatch(r["pair_id"]) or not HEX.fullmatch(r["month_id"]) or r["pair_id"] in seen:raise ValueError("invalid opaque or duplicate ID")
        seen.add(r["pair_id"])
        if r["cohort"] not in COUNTS or r["year"] not in (2025,2026) or r["provenance"] not in ("checkpoint_legacy","original_hourly"):raise ValueError("cohort metadata")
        counts[r["cohort"]]+=1
        if month_year.setdefault(r["month_id"],r["year"])!=r["year"]:raise ValueError("month/year inconsistency")
        if set(r["features"])!=set(FEATURES):raise ValueError("primary feature schema")
        for f,v in r["features"].items():
            if set(v)!={"event","control","reason"}:raise ValueError("member schema")
            for x in (v["event"],v["control"]):
                if x is not None and (isinstance(x,bool) or not isinstance(x,(float,int)) or not math.isfinite(x)):raise ValueError("invalid scalar")
            missing=v["event"] is None or v["control"] is None
            if missing != (v["reason"] is not None) or (missing and v["reason"] not in ("missing_frame","missing_field","coverage_failed","metadata_unverified","timing_failed")):raise ValueError("missing reason contract")
    if dict(counts)!=COUNTS:raise ValueError("cohort counts changed")
    expected={("pilot_6",2025,"checkpoint_legacy"):3,("pilot_6",2026,"checkpoint_legacy"):2,("pilot_6",2026,"original_hourly"):1,("locked_18",2025,"checkpoint_legacy"):17,("locked_18",2026,"checkpoint_legacy"):1}
    if co.Counter((r["cohort"],r["year"],r["provenance"]) for r in rows)!=expected:raise ValueError("cohort provenance or year changed")
    return rows
def sign_test(d):
    d=np.asarray(d);n=int(np.count_nonzero(d));k=int((d>0).sum())
    if n==0:return 1.
    return min(1.,2*sum(math.comb(n,j) for j in range(min(k,n-k)+1))/2**n)
def block_signflip(d,blocks):
    sums=np.array([sum(x for x,b in zip(d,blocks) if b==g) for g in sorted(set(blocks))],float)
    if len(sums)==0:return None
    if len(sums)>18:raise ValueError("exact enumeration cap")
    obs=abs(float(sums.sum()));tol=1e-12*max(1.,obs,float(np.abs(sums).sum()))
    hit=0
    for signs in itertools.product((-1,1),repeat=len(sums)):
        hit+=abs(float(np.dot(sums,signs)))>=obs-tol
    return hit/2**len(sums)
def holm(pvals):
    # Fixed family: unavailable p values occupy their original hypothesis slots.
    m=len(pvals);rank=sorted(range(m),key=lambda i:(1. if pvals[i] is None else pvals[i],i));out=[None]*m;running=0.
    for j,i in enumerate(rank):
        v=1. if pvals[i] is None else pvals[i]
        if not 0<=v<=1:raise ValueError("invalid p")
        running=max(running,min(1.,(m-j)*v))
        if pvals[i] is not None:out[i]=running
    return out
def bootstrap(d,blocks,seed=20261212,B=10000):
    d=np.asarray(d,float);groups=[d[np.array(blocks)==g] for g in sorted(set(blocks))]
    if len(d)<2:return None,None
    rng=np.random.default_rng(seed)
    pair=np.mean(d[rng.integers(0,len(d),(B,len(d)))],axis=1)
    pairci=np.quantile(pair,[.025,.975]).tolist()
    if len(groups)<8:return pairci,None
    sums=np.array([g.sum() for g in groups]);n=np.array([len(g) for g in groups])
    indices=rng.integers(0,len(groups),(B,len(groups)))
    means=sums[indices].sum(axis=1)/n[indices].sum(axis=1)
    return pairci,np.quantile(means,[.025,.975]).tolist()
def summary(rows,feature,confirmatory):
    d=[];blocks=[];reasons=co.Counter()
    for r in rows:
        v=r["features"][feature]
        if v["reason"] is not None:reasons[v["reason"]]+=1;continue
        d.append(v["event"]-v["control"]);blocks.append(r["month_id"])
    n=len(d);g=len(set(blocks));out=dict(n_expected=len(rows),n=n,month_blocks=g,missing_reasons=dict(reasons),mean=None,median=None,iqr=None,directional_counts=None,pair_bootstrap_mean_ci=None,month_bootstrap_mean_ci=None,loeo_mean_range=None,sign_test_p=None,block_signflip_p=None,holm_p=None,classification="inconclusive" if confirmatory else "descriptive")
    if not n:return out
    a=np.array(d,float)
    out.update(mean=float(a.mean()),median=float(np.median(a)),iqr=np.quantile(a,[.25,.75]).tolist(),directional_counts=dict(positive=int((a>0).sum()),negative=int((a<0).sum()),zero=int((a==0).sum())))
    if n>=2:out["loeo_mean_range"]=[float((a.sum()-a.max())/(n-1)),float((a.sum()-a.min())/(n-1))]
    out["pair_bootstrap_mean_ci"],out["month_bootstrap_mean_ci"]=bootstrap(a,blocks)
    if confirmatory and n>=15 and g>=8:
        out["sign_test_p"]=sign_test(a);out["block_signflip_p"]=block_signflip(a,blocks)
    return out
def classify(x,direction):
    p=x["holm_p"];ci=x["month_bootstrap_mean_ci"]
    if p is None or p>.05 or ci is None:return "inconclusive"
    if ci[0]*direction>0 and ci[1]*direction>0:return "directionally_supported_conditional"
    if ci[0]*direction<0 and ci[1]*direction<0:return "directionally_contradicted_conditional"
    return "inconclusive"
def analyze(rows):
    validate(rows)
    out={}
    for cohort in ("locked_18","pilot_6","pooled_24"):
        subset=[r for r in rows if cohort=="pooled_24" or r["cohort"]==cohort]
        confirm=cohort=="locked_18"
        v=[summary(subset,f,confirm) for f in FEATURES]
        if confirm:
            adj=holm([x["block_signflip_p"] for x in v])
            for i,x in enumerate(v):
                x["holm_p"]=adj[i];x["classification"]=classify(x,DIRECTION[i])
        out[cohort]=dict(zip(FEATURES,v))
    return out
def private_write(rows,path):
    validate(rows);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:json.dump(rows,f,allow_nan=False)
def synthetic_rows():
    key=b"synthetic-test-only-not-real-secret-2026"
    # Use artificial month strata; match only cohort sizes/year/provenance, not real dates.
    rows=[]
    for i in range(24):
        pilot=i<6;year=2025 if i<3 or 6<=i<23 else 2026
        src="original_hourly" if i==5 else "checkpoint_legacy"
        month=opaque(key,"month",str(year)+"|"+str(i%12))
        features={}
        for j,f in enumerate(FEATURES):
            delta=DIRECTION[j]*(1.+(i%5)*.1)
            if j==1:delta=0.
            if j==2:delta=-delta
            features[f]=dict(event=10+delta,control=10.,reason=None)
            if j==3 and 6<=i<10:features[f]=dict(event=None,control=10.,reason="metadata_unverified")
        rows.append(dict(pair_id=opaque(key,"pair",str(i)),cohort="pilot_6" if pilot else "locked_18",month_id=month,year=year,provenance=src,features=features,synthetic=True))
    return rows
def main():
    p=argparse.ArgumentParser();p.add_argument("--protocol",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.protocol.read_bytes();protocol=json.loads(raw)
    if tuple(x["feature"] for x in protocol["primary"])!=FEATURES or tuple(x["direction"] for x in protocol["primary"])!=DIRECTION or not protocol["gates"]["synthetic_only"] or protocol["gates"]["external_locked_allowed"]:raise ValueError("protocol mismatch")
    rows=synthetic_rows()
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"private.json";private_write(rows,path)
        if path.stat().st_mode&0o777!=0o600:raise ValueError("private permissions")
        result=analyze(json.loads(path.read_text()))
    locked=list(result["locked_18"].values())
    expected=["directionally_supported_conditional","inconclusive","directionally_contradicted_conditional","inconclusive"]
    if [x["classification"] for x in locked]!=expected:raise ValueError("synthetic inference expectations failed")
    out=dict(schema="wawp-phase5r4b2r3-synthetic-v1",status="synthetic_pass_candidate_protocol_only",protocol_sha256=hashlib.sha256(raw).hexdigest(),synthetic=True,external_case_retrieval=False,real_observation_access=False,primary_hypotheses=4,expected_classifications=expected,results=result,notes=["All numbers are synthetic, not meteorological findings. Conditional tests assume independent symmetric month blocks; no causal inference.","No real row persistence or storage authorization. Missing hypothesis remains in fixed Holm family. No confirmatory testing of pilot or pooled sample."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in out.items() if k!="results"}),flush=True)
    print(json.dumps({"locked_synthetic":result["locked_18"]},allow_nan=False),flush=True)
if __name__=="__main__":main()
