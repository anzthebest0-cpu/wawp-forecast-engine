"""Verify existing aggregate evidence and derive a durable aggregate-only register."""
import hashlib,json,sys,zipfile
from pathlib import Path
def read(w,i,digest,name):
    p=w/(str(i)+".zip")
    if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError("digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=[name]:raise ValueError("structure")
        return json.loads(z.read(name))
def run(w,out):
    a=read(w,16653396103,"d34adb592a7103e23a2d2ad33dbc0bab464ff39d7e34f5f4598b890525574405","aggregate.json")
    j=read(w,16648295168,"074b53483d1fadec893aa3411f8ff589d84c68055053ef9541998df87fd824fc","aggregate.json")
    v=read(w,16656215613,"d59330c6716ec2444774a74ec7b6365badbb8aec946db6ea43785d28dc5f99cf","manifest.json")
    assert not a["historical_receipt_verified"] and not j["historical_receipt_verified"]
    assert v["gates"]["live_activation"]=="disabled"
    # Verify earlier candidate source digests against unchanged checkout.
    for path,d in v["sha256"].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=d:raise ValueError("candidate source drift")
    z=a["results"];t=z["uncertainty"]["all"];w0=z["wind"]["all"]
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(status="development_only_verified_aggregate",temperature={"n":t["n"],"days":t["days"],"raw":t["point"]["family_equal"],"hour30":t["point"]["hour30"]},moisture=j["all_members"]["FAMILY_EQUAL"],wind={"n":w0["n"],"scores":w0["scores"],"probability":w0["probability"]},temperature_intervals=t["intervals"],rain=z["rain"]["cohorts"]["seven"]["12-48"]["full_available"],reproducibility={"candidate_source_digests_unchanged":True,"observed_python":v["python"],"observed_packages":v["packages"],"dependency_inventory_not_hash_lock":True},limitations=["Repeatedly examined retrospective development cases; no prospective validation","Receipt chronology unverified historically; observation checkpoint partly legacy","No private rows or individual timestamps; no paper submission or production changes"]),indent=2)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]))
