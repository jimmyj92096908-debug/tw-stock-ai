"""V113E.4.2: repeat pinned timestamp verification and inventory executable inputs.

No request to a timestamp server, no private upload, no model execution.
Inventory is a baseline, NOT a complete runtime dependency attestation.
"""
import argparse
import base64
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

PINS={
    "commitment":"b95ce693842170684aedca98bb798615521ba359a56819591b72d6c3a85e7eb8",
    "report.json":"c9c515f3b18f5badaac83ca5b306373ff0689b9c44450a450089fff6ed18a87b",
    "commitment.tsq":"054369d86edae6eea47952b39cc2c64c941db520b63d5df5e73f9e271cddfc18",
    "commitment.tsr":"d49490cd7f0e3a6b23ec9a0e7794852d747f7d27f88a0a93989f57f5825278ee",
    "root.der":"552f7bdcf1a7af9e6ce672017f4f12abf77240c78e761ac203d1d9d20ac89988",
    "intermediate.pem":"5e13de210e735b614d6ec948361aadef9dd6c0ef575382a75f57fd59e183b90e",
}
SIGNED=datetime(2026,12,5,4,4,17,tzinfo=timezone.utc)
DEADLINE=datetime(2026,12,6,16,tzinfo=timezone.utc)
MONTHS="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

def require(ok,msg):
    if not ok:raise ValueError(msg)

def safe_path(path):
    p=Path(path).absolute()
    for x in (p,*p.parents):
        s=x.lstat()
        require(not x.is_symlink() and not (getattr(s,"st_file_attributes",0)&
            getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",1024)),"REPARSE_POINT")
    return p

def read_pin(path,pin,limit=4*1024*1024):
    p=safe_path(path)
    require(p.is_file() and 0<p.stat().st_size<=limit,"FILE_SIZE")
    raw=p.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==pin,"PIN_MISMATCH:"+p.name)
    return raw

def parse_signed_time(detail):
    lines=re.findall(r"^Time stamp:\s*(.+)$",detail,re.M)
    require(len(lines)==1 and re.search(r"^Status: Granted\.$",detail,re.M)
        and re.search(r"^Hash Algorithm: sha256$",detail,re.M),"TSA_STATUS")
    m=re.fullmatch(r"([A-Za-z]{3})\s+(\d{1,2}) (\d{2}):(\d{2}):(\d{2}) (\d{4}) GMT",lines[0].strip())
    require(m is not None and m[1] in MONTHS,"TSA_TIME_FORMAT")
    t=datetime(int(m[6]),MONTHS.index(m[1])+1,int(m[2]),int(m[3]),int(m[4]),int(m[5]),tzinfo=timezone.utc)
    require(t==SIGNED and t<DEADLINE,"TSA_TIME_PIN")
    return t

def check_report(r,c):
    require(r["status"]=="V113E41_SIGNED_TIMESTAMP_CHECK_COMPLETE"
        and r["commitment_sha256"]==PINS["commitment"]
        and r["receipt_sha256"]==PINS["commitment.tsr"]
        and r["query_sha256"]==PINS["commitment.tsq"]
        and r["root_sha256"]==PINS["root.der"]
        and r["intermediate_sha256"]==PINS["intermediate.pem"]
        and datetime.fromisoformat(r["signed_timestamp_utc"])==SIGNED
        and datetime.fromisoformat(r["deadline"])==DEADLINE
        and all(r[k] is True for k in ("signature_verified","query_verified","digest_verified","before_deadline","original_receipt_reused","original_receipt_unchanged"))
        and all(r[k] is False for k in ("certificate_revocation_verified","prospective_protocol_activated","profitability_verified","trade_authorized"))
        and r["selected_paths"]==566 and r["model_release"]=="BLOCKED","REPORT_SCOPE")
    require(c["status"]=="V113E3_LOCAL_PREENTRY_COMMITMENT_CANDIDATE"
        and c["selected_paths"]==566 and c["window_count"]==4
        and c["signal_generation_kind"]=="HISTORICAL_RECONSTRUCTION"
        and c["primary_stride_windows"]==0 and c["historical_primary_arm_unchanged"] is True
        and c["no_retroactive_signal_claim"] is True
        and c["prospective_protocol_activated"] is False and c["trade_authorized"] is False
        and c["model_release"]=="BLOCKED","COMMITMENT_SCOPE")

def command(exe,args,cwd):
    r=subprocess.run([str(exe),*map(str,args)],cwd=cwd,stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=False)
    require(r.returncode==0,"COMMAND_FAILED:"+r.stderr.decode("utf-8","replace")[-2000:])
    return r.stdout

def verify(commitment,evidence,openssl):
    raw=read_pin(commitment,PINS["commitment"])
    files={k:read_pin(evidence/k,pin) for k,pin in PINS.items() if k!="commitment"}
    check_report(json.loads(files["report.json"].decode("utf-8-sig")),json.loads(raw))
    exe=safe_path(openssl)
    with tempfile.TemporaryDirectory(prefix="v113e42-") as folder:
        t=Path(folder)
        # Only a pinned single root is trusted. Original files are never edited.
        for k in ("commitment.tsq","commitment.tsr","intermediate.pem"):
            (t/k).write_bytes(files[k])
        pem=b"-----BEGIN CERTIFICATE-----\n"+base64.encodebytes(files["root.der"])+b"-----END CERTIFICATE-----\n"
        (t/"root.pem").write_bytes(pem)
        (t/"empty-trust").mkdir()
        (t/"commitment.json").write_bytes(raw)
        version=command(exe,["version"],t).decode("ascii").strip()
        common=["ts","-verify","-in","commitment.tsr","-CAfile","root.pem",
            "-CApath","empty-trust","-untrusted","intermediate.pem","-attime",str(int(SIGNED.timestamp()))]
        for args in (["-queryfile","commitment.tsq"],["-data","commitment.json"]):
            result=command(exe,common+args,t).decode("ascii").strip()
            require(result=="Verification: OK","VERIFY_OUTPUT")
        detail=command(exe,["ts","-reply","-in","commitment.tsr","-text"],t).decode("ascii")
        signed=parse_signed_time(detail)
    require(read_pin(commitment,PINS["commitment"])==raw
        and all(read_pin(evidence/k,PINS[k])==b for k,b in files.items()),"EVIDENCE_CHANGED")
    return {"signed_timestamp_utc":signed.isoformat(),"openssl_version":version,
        "original_query_reverified":True,"original_commitment_reverified":True,
        "signature_verified_at_signed_time":True,"before_deadline":True,
        "certificate_revocation_verified":False,"pins":PINS}

def inventory(repo,expected_head):
    require(re.fullmatch(r"[0-9a-f]{40}",expected_head) is not None,"HEAD_FORMAT")
    def git(*args):return command("git",args,repo)
    require(git("rev-parse","HEAD").decode().strip()==expected_head
        and not git("status","--porcelain"),"CLEAN_PINNED_WORKTREE")
    names=git("ls-files","-z").decode("utf-8").split("\0")
    paths=sorted(n for n in names if n.endswith(".py") and n.startswith(("scripts/","tests/")))
    require(0<len(paths)<=10000 and len(paths)==len(set(paths)),"SOURCE_SCOPE")
    rows=[]
    for name in paths:
        p=safe_path(repo/name)
        require(p.is_relative_to(repo) and p.is_file() and p.stat().st_size<=8*1024*1024,"SOURCE_FILE")
        raw=p.read_bytes()
        rows.append({"path":name,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
    packages=sorted(({"name":dist.metadata["Name"],"version":dist.version}
        for dist in importlib.metadata.distributions() if dist.metadata["Name"]),
        key=lambda r:(r["name"].lower(),r["version"]))
    require(not git("status","--porcelain") and git("rev-parse","HEAD").decode().strip()==expected_head,"SOURCE_CHANGED")
    return {"git_head":expected_head,"tracked_python_sources":rows,"source_count":len(rows),
        "python_version":sys.version,"installed_distribution_versions":packages,
        "package_content_hashes_verified":False,"native_libraries_verified":False,
        "full_executable_dependency_manifest_verified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","commitment","evidence","openssl","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--expected-head",required=True)
    x=p.parse_args()
    root=safe_path(x.root);commitment=safe_path(x.commitment);evidence=safe_path(x.evidence)
    out=x.output.absolute();repo=safe_path(Path.cwd())
    require(root.is_dir() and all(q.parent==root for q in (commitment,evidence,out))
        and evidence.is_dir() and out.suffix==".json" and not out.exists() and not out.is_symlink()
        and not (root/".git").exists(),"PRIVATE_SCOPE")
    proof=verify(commitment,evidence,x.openssl)
    manifest=inventory(repo,x.expected_head)
    report={"status":"V113E42_OFFLINE_EVIDENCE_MANIFEST_COMPLETE",
        "timestamp_evidence":proof,"execution_inventory":manifest,"selected_paths":566,
        "historical_replay_only":True,"independent_timestamp_signature_reverified":True,
        "full_executable_dependency_manifest_verified":False,"prospective_protocol_activated":False,
        "profitability_verified":False,"new_timestamp_requests":0,"http_requests":0,
        "model_fit_runs":0,"actual_predictions_issued":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}
    raw=json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
    require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    with out.open("xb") as f:f.write(raw)
    print(json.dumps({**report,"execution_inventory":{k:z for k,z in manifest.items() if k!="tracked_python_sources"},
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2))
    print(out)

if __name__=="__main__":main()
