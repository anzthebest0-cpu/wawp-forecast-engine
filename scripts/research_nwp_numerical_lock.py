"""Hash one resolved wheel per pinned numerical dependency; scope CPython 3.12 Linux x86_64."""
import hashlib,json,re,sys
from pathlib import Path
def main(pins,wheels,out):
    expected={}
    for line in pins.read_text().splitlines():
        if not line.strip():continue
        name,ver=line.split("==")
        expected[name.replace("-","_").lower()]=(name,ver)
    records={}
    for p in wheels.iterdir():
        if not p.is_file() or p.suffix!=".whl":raise ValueError("wheel only")
        parts=p.name.split("-")
        name,ver=parts[:2]
        k=name.lower()
        if k not in expected or expected[k][1]!=ver or k in records:raise ValueError("unexpected wheel")
        with p.open("rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
        records[k]={"filename":p.name,"sha256":sha,"bytes":p.stat().st_size}
    if set(records)!=set(expected):raise ValueError("missing wheel")
    out.mkdir(parents=True,exist_ok=True)
    (out/"requirements-numerical-hashed.txt").write_text("\n".join(f"{expected[k][0]}=={expected[k][1]} --hash=sha256:{records[k]['sha256']}" for k in sorted(expected))+"\n")
    (out/"wheel-inventory.json").write_text(json.dumps({"scope":"numerical dependencies only, platform-specific wheels","wheels":records,"total_bytes":sum(v["bytes"] for v in records.values()),"full_runner_locked":False},indent=2)+"\n")
if __name__=="__main__":main(*map(Path,sys.argv[1:]))
