"""Verify historical aggregate and register fixed candidate recipes; not a live freeze."""
import hashlib,json,sys,zipfile
from pathlib import Path
def read(p,sha):
    if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError("archive digest")
    with zipfile.ZipFile(p) as z:
        if z.namelist()!=["aggregate.json"]:raise ValueError("archive structure")
        return json.loads(z.read("aggregate.json"))
def main():
    p,q,out=map(Path,sys.argv[1:])
    x=read(p,"d34adb592a7103e23a2d2ad33dbc0bab464ff39d7e34f5f4598b890525574405")
    y=read(q,"074b53483d1fadec893aa3411f8ff589d84c68055053ef9541998df87fd824fc")
    w=x["results"]["wind"]["all"];u=x["results"]["uncertainty"]["all"]
    t=y["all_members"]["FAMILY_EQUAL"]
    result=dict(schema="wawp-candidate-consolidation-v1",status="fixed_recipe_proposed_not_prospective_activation",
        temperature=dict(recipe="family_equal_hour30",evidence=u["point"]["hour30"],baseline=u["point"]["family_equal"],n=u["n"]),
        thermodynamic=dict(recipe="cap30 primary physically coherent comparator, log30 secondary fixed; no 14d promotion",evidence=t),
        wind=dict(recipe="scalar_bias_direction primary point comparator; logistic lowwind separate probability; event_guard sensitivity only",evidence=w),
        uncertainty=dict(recipe="global prequential80 with unique mature valid hours, 60d pool; raw member comparator",evidence=u),
        rainfall=dict(status="not_ready",evidence=x["results"]["rain"]["cohorts"]["seven"]["12-48"]["full_available"]),
        gates=["Independent institutional authorization, station metadata and label custody","Prospective issuance and actual receipt chronology; independent signed ledger","Pinned source code and dependencies, candidate specification, missingness and score protocol","No production change, no live activation, no fitted parameter export, no historical superiority claim"])
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+"\n")
if __name__=="__main__":main()
