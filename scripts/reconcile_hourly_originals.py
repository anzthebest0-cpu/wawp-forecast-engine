"""Read-only reconciliation of overlapping original WAWP monthly hourly copies."""
from __future__ import annotations
import argparse, datetime as dt, json
from pathlib import Path
from scripts.audit_full_minute_archive import HOUR,index,original_hourly,sha

def records(path):
    # Reuse verified station, month, layout and uniqueness contract.
    rain=original_hourly(path)
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    header=[line.split() for line in lines[:4]]
    out={}
    for line in lines[4:]:
        if not line.strip():continue
        p=line.split()
        t=dt.datetime.strptime(p[1]+p[2].zfill(2),"%Y%m%d%H")
        out[t]=tuple(p[3:])
    return header,out,rain

def compare(drive,release):
    ha,a,ar=records(drive);hb,b,br=records(release)
    overlap=a.keys()&b.keys();only_a=a.keys()-b.keys();only_b=b.keys()-a.keys()
    changes=sum(a[t]!=b[t] for t in overlap)
    rain_changes=sum(ar[t]!=br[t] for t in overlap)
    header_equal=ha==hb
    if not header_equal or not overlap or changes:
        status="conflict"
    elif not only_a and not only_b:
        status="equivalent_records"
    elif only_a and not only_b and min(only_a)>max(b):
        status="drive_strict_extension"
    elif only_b and not only_a and min(only_b)>max(a):
        status="release_strict_extension"
    else:
        status="nonappend_coverage_difference"
    return {"month":HOUR.fullmatch(drive.name)[1],"status":status,"byte_identical":sha(drive)==sha(release),
            "header_equal":header_equal,"drive_rows":len(a),"release_rows":len(b),"overlap_rows":len(overlap),
            "drive_only":len(only_a),"release_only":len(only_b),"overlap_record_differences":changes,
            "overlap_rain_differences":rain_changes}

def reconcile(drive,release):
    a,b=index(drive,HOUR),index(release,HOUR);selected={};report=[]
    for month in sorted(a.keys()|b.keys()):
        if month in a and month in b:
            r=compare(a[month],b[month]);report.append(r)
            if r["status"] in ("equivalent_records","drive_strict_extension"):selected[month]=a[month]
            elif r["status"]=="release_strict_extension":selected[month]=b[month]
            # No fallback for conflicts or nonappend coverage.
        else:selected[month]=a.get(month) or b[month]
    return selected,report,set(a)|set(b)

def main():
    p=argparse.ArgumentParser()
    for k in ("drive","release","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();selected,report,all_months=reconcile(a.drive,a.release)
    if not report:raise ValueError("no overlapping originals; check retrieval")
    r={"schema":"wawp-hourly-copy-reconciliation-v1","comparisons":report,
       "quarantined_months":sorted(all_months-set(selected))}
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps(r),flush=True)
if __name__=="__main__":main()
