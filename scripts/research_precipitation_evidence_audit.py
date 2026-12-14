"""Artifact-only evidence integrity and arithmetic audit; no raw archives."""
import argparse,hashlib,json,math,os,subprocess,zipfile
from pathlib import Path
PINS={
 "e1":(16756651219,"e295c573bb62faa9bc48dacd30c797e284f18dff3bd6034fb2c25a373c1e7234",10786),
 "qm":(16759175001,"11b16772cdf2c00e91b5cbdd9835666674572cc8a7244c4f54ee3320692c611d",20760),
 "ablation":(16757837433,"eda22d794e47d499b421d4b3aecb6afa06f2a9201a5c123323c7a101e42d08ae",4413),
 "adaptive":(16760900158,"e652170408e2c8dab73383812b297b9e7083e2ccef6b823d1740231e0d93ab31",21730),
 "hurdle":(16762962677,"c70b3cb773a51215ffda999375edae41a226b1a71e4ee5e3d88607669befe553",5316),
 "intensity":(16760873820,"e03f30ad4d942105a947b1a9e56393f692ffad3a5059cc25927005844d2c54aa",12654)}
def near(a,b):
    assert math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10),(a,b)
def ratio(a,b):
    return a/b if b else None
def verify_e1(x):
    assert x["all_member_hours"]==4219 and x["available_member_hours"]==4224
    out={}
    for q,r in x["thresholds"].items():
        wet=r["observed_wet"];a=r["wet_member_count_histogram"];d=r["dry_member_count_histogram"]
        assert sum(a)==wet and sum(d)==4219-wet and a[0]==r["all_members_missed"]
        for k,v in r["scores"].items():
            c=v["cells"];h,m,f,n=[c[i]["count"] for i in ("hits","misses","false_alarms","correct_negatives")]
            assert h+m==wet and h+m+f+n==4219
            for key,val in (("POD",ratio(h,h+m)),("FAR",ratio(f,h+f)),("CSI",ratio(h,h+m+f))):
                if val is None: assert v[key] is None
                else:near(v[key],val)
            near(sum(i["absolute_error_per_all_hour"] for i in c.values()),v["MAE"])
            near(sum(i["signed_error_per_all_hour"] for i in c.values()),v["bias"])
        med=r["scores"]["median"]["cells"]["hits"]["count"];anyhit=wet-a[0]
        assert r["scores"]["any_member_max"]["cells"]["hits"]["count"]==anyhit
        assert anyhit-med==r["median_missed_with_member_hit"]
        out[q]={"wet":wet,"median_hits":med,"any_hit":anyhit,"all_miss":a[0]}
    return out
def audit(z):
    digests={z["e1"]["snapshot_sha256"],z["qm"]["source_sha256"],*[z[k]["sha256"] for k in ("ablation","adaptive","hurdle","intensity")]}
    assert len(digests)==1
    e1=verify_e1(z["e1"]);assert e1==verify_e1(z["qm"]["e1"])
    qm=z["qm"]["amounts"];raw=qm["raw_mean"]["1.0"]["MAE"]
    qms={k:{"MAE":qm[k]["1.0"]["MAE"],"relative_change":qm[k]["1.0"]["MAE"]/raw-1} for k in ("raw_mean","legacy_empirical_mean","db_historical_prior_mean","frequency_qm_mean")}
    a=z["ablation"]["targets"]["6h_ge_1.0"]
    assert a["n"]==689 and a["wet"]==79 and not a["ml_gate"]["admitted"]
    ad=z["adaptive"]["targets"]["6h_ge_1.0"];s=ad["reused_evaluation"]
    assert (s["n"],s["wet"])==(690,80) and ad["development_selected"]=="intercept_adjusted_90"
    bs=s["scores"];gain=1-bs["intercept_adjusted_90"]["BS"]/bs["full_awos_climatology"]["BS"]
    near(gain,s["vs_climatology"]["intercept_adjusted_90"]["BSS"])
    h=z["hurdle"]["hurdle"]["6h_ge_1.0"]["reused_evaluation"]
    i=z["intensity"]["distributions"];t=i["reused_evaluation"];v=t["scores"]
    assert (t["n"],t["wet"])==(690,80) and i["development_selected"]=="pooled"
    near(h["scores"]["adaptive_hurdle"]["CRPS"],v["pooled"]["CRPS"])
    near(h["scores"]["raw_ensemble"]["CRPS"],v["raw"]["CRPS"])
    gains={k:1-v["pooled"]["CRPS"]/v[k]["CRPS"] for k in ("raw","awos_climatology")}
    near(gains["raw"],v["pooled"]["vs_raw"]["skill"]);near(gains["awos_climatology"],v["pooled"]["vs_awos_climatology"]["skill"])
    u=z["intensity"]["physics"]["UKMO_GLOBAL_10KM_moisture"]["reused_evaluation"]
    ug=1-u["augmented"]["BS"]/u["baseline"]["BS"];near(ug,u["paired"]["BSS"])
    return {"status":"aggregate_arithmetic_verified","snapshot_sha256":next(iter(digests)),"e1":e1,
      "qm":qms,"database_prior_fit":z["qm"]["qm_fit"],"ml_admitted":False,"adaptive_BSS":gain,
      "conditional_distribution_CRPS_skill":gains,"UKMO_moisture_own_model_BSS":ug,
      "boundary_difference":{"static_n":a["n"],"adaptive_n":s["n"],"static_wet":a["wet"],"adaptive_wet":s["wet"]},
      "limitations":["No raw-data independent reproduction","Bootstrap intervals not recomputed","No new forecast acquisition","Aggregate ZIPs verified against fixed metadata and SHA256"]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--work",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    repo=os.environ["GITHUB_REPOSITORY"];a.work.mkdir(parents=True,exist_ok=True);z={}
    for k,(aid,digest,size) in PINS.items():
        root=f"repos/{repo}/actions/artifacts/{aid}"
        meta=json.loads(subprocess.check_output(["gh","api",root]))
        assert meta["id"]==aid and meta["size_in_bytes"]==size and not meta["expired"] and meta["digest"]=="sha256:"+digest
        target=a.work/(k+".zip")
        with target.open("xb") as f:subprocess.run(["gh","api",root+"/zip"],stdout=f,check=True)
        assert target.stat().st_size==size and hashlib.sha256(target.read_bytes()).hexdigest()==digest
        with zipfile.ZipFile(target) as f:
            files=[i for i in f.infolist() if not i.is_dir()]
            assert len(files)==1 and files[0].filename.endswith(".json") and files[0].file_size<5_000_000
            z[k]=json.loads(f.read(files[0]))
        print("Verified aggregate",k,aid)
    out=audit(z);out["artifact_pins"]=PINS
    with a.out.open("x") as f:json.dump(out,f,indent=2,allow_nan=False)
    print("Evidence audit",json.dumps(out,allow_nan=False))
if __name__=="__main__":main()
