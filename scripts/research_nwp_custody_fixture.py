"""Offline Ed25519 custody boundary demonstration using OpenSSL; no external TSA."""
import hashlib,json,subprocess,tempfile,sys
from pathlib import Path
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(x):return hashlib.sha256(canonical(x)).hexdigest()
def cmd(*a):return subprocess.run(a,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
def sign(w,key,payload):
    (w/"payload").write_bytes(canonical(payload))
    cmd("openssl","pkeyutl","-sign","-rawin","-inkey",str(key),"-in",str(w/"payload"),"-out",str(w/"sig"))
    return (w/"sig").read_bytes()
def verify(w,pub,payload,sig):
    (w/"payload").write_bytes(canonical(payload));(w/"sig").write_bytes(sig)
    try:cmd("openssl","pkeyutl","-verify","-rawin","-pubin","-inkey",str(pub),"-in",str(w/"payload"),"-sigfile",str(w/"sig"))
    except subprocess.CalledProcessError:return False
    return True
def inventory(schedule,records):
    if set(records)-set(schedule):raise ValueError("unexpected slot")
    return [{"slot":k,"record_sha256":sha(records[k]) if k in records else None} for k in sorted(schedule)]
def run(out):
    with tempfile.TemporaryDirectory() as t:
        w=Path(t);keys={}
        for role in ("forecaster","custodian","label"):
            k=w/(role+".pem");p=w/(role+".pub")
            cmd("openssl","genpkey","-algorithm","ED25519","-out",str(k))
            cmd("openssl","pkey","-in",str(k),"-pubout","-out",str(p));keys[role]=(k,p)
        schedule=["fixture-1","fixture-2","fixture-3"]
        records={"fixture-1":{"value":29,"synthetic":True},"fixture-2":{"status":"abstained","synthetic":True}}
        manifest={"synthetic":True,"schedule_sha256":sha(schedule),"inventory":inventory(schedule,records)}
        receipt=sign(w,keys["custodian"][0],manifest)
        assert verify(w,keys["custodian"][1],manifest,receipt)
        assert not verify(w,keys["forecaster"][1],manifest,receipt)
        removed=dict(records);removed.pop("fixture-1")
        changed=dict(manifest,inventory=inventory(schedule,removed))
        assert not verify(w,keys["custodian"][1],changed,receipt)
        rewritten=dict(records);rewritten["fixture-1"]={"value":30,"synthetic":True}
        assert not verify(w,keys["custodian"][1],dict(manifest,inventory=inventory(schedule,rewritten)),receipt)
        wrong_schedule=schedule[:-1]
        assert not verify(w,keys["custodian"][1],dict(manifest,schedule_sha256=sha(wrong_schedule),inventory=inventory(wrong_schedule,records)),receipt)
        label={"synthetic":True,"value":28,"slot":"fixture-1"}
        label_sig=sign(w,keys["label"][0],label)
        assert verify(w,keys["label"][1],label,label_sig) and not verify(w,keys["custodian"][1],label,label_sig)
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(status="offline_fixture_only",algorithm="Ed25519",record_deletion_detected=True,record_rewrite_detected=True,schedule_change_detected=True,wrong_role_rejected=True,label_key_separation=True,missing_slot_represented=True,external_timestamp=False,offsite_custody=False,real_keys_created=False,limitations=["Keys generated and destroyed in one fixture runner; not independent parties","Signed inventory detects deletion only relative to already independently retained manifest","No trusted time, production service, or new external disclosure"]),indent=2)+"\n")
if __name__=="__main__":run(Path(sys.argv[1]))
