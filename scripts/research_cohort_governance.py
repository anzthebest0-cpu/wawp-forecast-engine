"""R4b-P1: offline cohort verification and synthetic encrypted persistence only.
No CLI for real inputs, no archive retrieval, no operational changes.
"""
from __future__ import annotations
import argparse,collections as co,datetime as dt,hashlib,hmac,json,math,os,re,secrets,stat,tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from scripts.research_multiscale_manifest import digest
from scripts.research_integrated_features import pick,REAL_ELIGIBLE,REAL_SOURCES,REAL_PILOT,PROTOCOL_SHA
from scripts.research_multiscale_inference import FEATURES,opaque
from scripts.research_multiscale_minute_qc import required_days
HEX=re.compile(r"[0-9a-f]{64}")
ORIGINAL="1d686b41d303da83a1e44aacf5a0c14cb7069060eacef9f4effc1924a8a9e038"
SOURCE_ORIGINAL="fb484fdfd2c2531b22dd0a4b3ac6c16cefcd38eaeaef44a443f88fae0466870d"
REAL_SCHEMA="wawp-phase5r4b1b-private-v1"
MAGIC=b"WAWP-R4B-P1-SYNTHETIC-v1\0"
AAD=MAGIC+PROTOCOL_SHA.encode()
REASONS={"missing_frame","missing_field","coverage_failed","metadata_unverified","timing_failed"}
EXPECTED_STRATA={(2025,"checkpoint_legacy"):20,(2026,"checkpoint_legacy"):3,(2026,"original_hourly"):1}
PILOT_STRATA={(2025,"checkpoint_legacy"):3,(2026,"checkpoint_legacy"):2,(2026,"original_hourly"):1}
LOCKED_STRATA={(2025,"checkpoint_legacy"):17,(2026,"checkpoint_legacy"):1}
METADATA_REQUIRED=("awos_coordinates","barometer_elevation_m_amsl","pressure_reduction_method","rain_gauge_model","rain_gauge_tip_mm","rain_gauge_calibration_records","logger_reset_documentation","logger_clock_verification","independent_gauge_archive")
def strata(rows):return co.Counter((x["pair"]["year"],x["pair"]["provenance"]) for x in rows)
def _verify(manifest,expected,sources,pilot,original):
    # Internal pure validator; no data access. Real wrapper pins all digests.
    if set(manifest)!={"schema","original_manifest_sha256","minute_sources","eligible"} or manifest["schema"]!=REAL_SCHEMA or manifest["original_manifest_sha256"]!=original:raise ValueError("manifest contract")
    if not hmac.compare_digest(digest(manifest),expected) or not hmac.compare_digest(digest(manifest["minute_sources"]),sources):raise ValueError("eligible/source digest mismatch")
    rows=manifest["eligible"];ids={digest(x["pair"]) for x in rows}
    if len(rows)!=24 or len(ids)!=24 or strata(rows)!=EXPECTED_STRATA:raise ValueError("eligible cohort membership")
    if any(set(x)!={"pair","minute_header_sha256","candidate_onset_offset_min"} or not HEX.fullmatch(x["minute_header_sha256"]) or x["candidate_onset_offset_min"] not in (0,15,30,45) for x in rows):raise ValueError("eligible row contract")
    selected=pick(rows);pids={digest(x["pair"]) for x in selected}
    if len(selected)!=6 or len(pids)!=6 or not pids<=ids or strata(selected)!=PILOT_STRATA or digest(selected)!=pilot:raise ValueError("pilot identity mismatch")
    remaining=[x for x in rows if digest(x["pair"]) not in pids]
    if len(remaining)!=18 or strata(remaining)!=LOCKED_STRATA:raise ValueError("locked membership mismatch")
    # Only the six allowed rows leave the validator. Never return locked rows.
    return selected
def verify_real_manifest(manifest,original_manifest):
    """Call only on already authorized, locally reconstructed inputs; not invoked by R4b-P1."""
    if digest(original_manifest)!=ORIGINAL or digest(original_manifest["source"])!=SOURCE_ORIGINAL or len(original_manifest["pairs"])!=30:raise ValueError("original manifest/source mismatch")
    selected=_verify(manifest,REAL_ELIGIBLE,REAL_SOURCES,REAL_PILOT,ORIGINAL)
    original_ids={digest(x) for x in original_manifest["pairs"]}
    if len(original_ids)!=30 or not {digest(x["pair"]) for x in manifest["eligible"]}<=original_ids:raise ValueError("eligible lineage mismatch")
    return selected
def verify_requested(selected,requested,expected=REAL_PILOT):
    if len(requested)!=6 or requested!=selected or digest(requested)!=expected:raise ValueError("requested pilot identity/order mismatch")
def verify_minute_sources(selected,frozen_sources,actual_sources):
    # Actual list must be obtained from existing reader (file SHA + header digest).
    required={d.strftime("%Y%m%d") for d in required_days([x["pair"] for x in selected])}
    def index(rows):
        out={}
        for row in rows:
            if not isinstance(row,list) or len(row)!=3 or not re.fullmatch(r"\d{8}",row[0]) or any(not HEX.fullmatch(x) for x in row[1:]) or row[0] in out:raise ValueError("source record contract")
            out[row[0]]=tuple(row)
        return out
    f=index(frozen_sources);a=index(actual_sources)
    if set(a)!=required or not required<=set(f) or any(a[d]!=f[d] for d in required):raise ValueError("selected minute source drift or missing day")
    return len(required)
def metadata_readiness(meta):
    # Presence only, NOT certification. Human review of evidence still required.
    return {"missing_fields":[k for k in METADATA_REQUIRED if meta.get(k) in (None,"",[],{})],"verified":False,"review_required":True}
def keys(master):
    if not isinstance(master,bytes) or len(master)!=32:raise ValueError("master key must contain 32 random bytes")
    k=HKDF(algorithm=hashes.SHA256(),length=64,salt=None,info=b"WAWP-R4b-P1-synthetic-key-separation-v1").derive(master)
    return k[:32],k[32:]
def identities(selected,master):
    _,idkey=keys(master)
    return {opaque(idkey,"pair",digest(x["pair"])):opaque(idkey,"month",str(x["pair"]["year"])+"|"+str(x["pair"]["month"])) for x in selected}
def validate_rows(rows,allowed):
    # Strict synthetic feature-only format; no timestamps, paths, raw records or free text.
    if len(rows)!=6 or len(allowed)!=6 or {x["pair_id"] for x in rows}!=set(allowed):raise ValueError("feature membership")
    for x in rows:
        if set(x)!={"pair_id","month_id","cohort","synthetic","features"} or x["synthetic"] is not True or x["cohort"]!="pilot_6" or x["month_id"]!=allowed[x["pair_id"]]:raise ValueError("synthetic feature row contract")
        if set(x["features"])!=set(FEATURES):raise ValueError("feature allowlist")
        for f in x["features"].values():
            if set(f)!={"event","control","reason"}:raise ValueError("feature member contract")
            for val in (f["event"],f["control"]):
                if val is not None and (isinstance(val,bool) or not isinstance(val,(float,int)) or not math.isfinite(val)):raise ValueError("feature scalar contract")
            missing=f["event"] is None or f["control"] is None
            if missing!=(f["reason"] is not None) or (missing and f["reason"] not in REASONS):raise ValueError("missing reason contract")
def write_synthetic(rows,path,master,allowed):
    validate_rows(rows,allowed)
    path=Path(path);parent=path.parent
    # Local Linux directory must already be owner-only, not a symlink.
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:raise ValueError("storage directory must be owned, mode 0700")
    key,_=keys(master);nonce=secrets.token_bytes(12)
    plain=json.dumps(rows,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    data=MAGIC+nonce+AESGCM(key).encrypt(nonce,plain,AAD)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True);raise
    return len(data)
def read_synthetic(path,master,allowed):
    path=Path(path);fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600 or st.st_size>1_000_000:raise ValueError("encrypted file permissions/size")
        data=f.read()
    if not data.startswith(MAGIC) or len(data)<len(MAGIC)+28:raise ValueError("encrypted format")
    i=len(MAGIC);key,_=keys(master)
    rows=json.loads(AESGCM(key).decrypt(data[i:i+12],data[i+12:],AAD))
    validate_rows(rows,allowed);return rows
def fixture():
    # Artificial calendar only. No dates from the historical station manifest.
    rows=[]
    for i in range(24):
        year=2025 if i<20 else 2026;month=i%12+1;day=2 if i<12 else 12
        provenance="original_hourly" if i==23 else "checkpoint_legacy"
        pair=dict(year=year,month=month,local_hour=14,header=provenance,provenance=provenance,event_utc=dt.datetime(year,month,day,6).isoformat(),control_utc=dt.datetime(year,month,day+2,6).isoformat())
        rows.append(dict(pair=pair,minute_header_sha256=digest("synthetic header"),candidate_onset_offset_min=15))
    selected=pick(rows)
    dates=sorted({d.strftime("%Y%m%d") for d in required_days([x["pair"] for x in selected])})
    sources=[[d,digest(["synthetic source",d]),digest("synthetic header")] for d in dates]
    manifest=dict(schema=REAL_SCHEMA,original_manifest_sha256=digest("synthetic original"),minute_sources=sources,eligible=rows)
    return manifest,selected
def feature_fixture(selected,master):
    allowed=identities(selected,master)
    rows=[dict(pair_id=p,month_id=m,cohort="pilot_6",synthetic=True,features={f:dict(event=1.,control=0.,reason=None) for f in FEATURES}) for p,m in allowed.items()]
    return rows,allowed
def main():
    p=argparse.ArgumentParser();p.add_argument("--protocol",type=Path,required=True);p.add_argument("--metadata",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if hashlib.sha256(a.protocol.read_bytes()).hexdigest()!=PROTOCOL_SHA:raise ValueError("protocol changed")
    protocol=json.loads(a.protocol.read_text());g=protocol["gates"]
    if not g["synthetic_only"] or any(g[k] for k in ("external_pilot_allowed","external_locked_allowed","production_allowed","private_storage_approved","station_metadata_verified")):raise ValueError("authorization gate changed")
    m,selected=fixture();pinned=digest(selected)
    verified=_verify(m,digest(m),digest(m["minute_sources"]),pinned,m["original_manifest_sha256"])
    verify_requested(verified,selected,pinned);days=verify_minute_sources(verified,m["minute_sources"],m["minute_sources"])
    master=secrets.token_bytes(32);rows,allowed=feature_fixture(verified,master)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"features.enc";size=write_synthetic(rows,path,master,allowed)
        if read_synthetic(path,master,allowed)!=rows:raise ValueError("encrypted roundtrip mismatch")
    readiness=metadata_readiness(json.loads(a.metadata.read_text()))
    report=dict(schema="wawp-phase5r4b2r4b-p1-governance-v1",status="synthetic_governance_pass_real_retrieval_disabled",synthetic=True,synthetic_eligible=24,synthetic_pilot_verified=6,synthetic_locked_features_accessed=0,synthetic_selected_minute_source_records_verified=days,encrypted_synthetic_roundtrip=True,encrypted_synthetic_bytes=size,synthetic_storage_cleaned=not path.exists(),actual_station_metadata=readiness,real_manifest_verified=False,real_storage_approved=False,real_pilot_allowed=False,real_locked_allowed=False,external_atmospheric_bytes=0,protocol_sha256=PROTOCOL_SHA,notes=["Offline real verifier implemented with immutable original/eligible/source/pilot hashes; real manifest not supplied or accessed in this phase.","AES-256-GCM with random nonce and HKDF key separation; synthetic local prototype only. No real key configured, no persistent storage destination authorized.","Only four primary feature rows tested. Secondary-feature schema and real storage/retention/recovery review remain pending. No real rows in logs or artifacts."])
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report),flush=True)
if __name__=="__main__":main()
