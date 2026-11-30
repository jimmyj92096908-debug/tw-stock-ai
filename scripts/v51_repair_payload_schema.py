"""Bounded inner schema inspection; no financial values emitted or joined."""
import argparse
import hashlib
import json
from pathlib import Path
from scripts.v51_fundamental_density_audit import shape,REPAIR_PATHS,LIMIT
from scripts.v51_integrated_ridge_research import unique,finite,reject

PINS=dict(zip(REPAIR_PATHS,(
    "7a6c644f48d29100f089ec0ece82b697fc9626b8e104a00ff2ac2a86bac802e8",
    "26bc12099c074acf29cebb4b9b040026bc46de1bdde578527d3e6da8560d4c9d",
)))
FOLDERS=("v67-cashflow-reconstruction","v71-q2-cashflow-recovery")
def inspect(root,relative):
    p=root/relative
    if not p.is_file():
        return {"file":relative,"status":"NOT_FOUND"}
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("PATH_ESCAPE")
    before=p.stat()
    if not 0<before.st_size<=LIMIT:
        return {"file":relative,"status":"SIZE_LIMIT","bytes":before.st_size}
    raw=p.read_bytes()
    after=p.stat()
    if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size:
        raise ValueError("FILE_CHANGED")
    digest=hashlib.sha256(raw).hexdigest()
    if relative in PINS and digest!=PINS[relative]:
        raise ValueError("PINNED_REPAIR_DRIFT")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
    if not isinstance(obj,dict):
        raise ValueError("ROOT")
    payload=obj.get("payload",obj)
    if not isinstance(payload,dict):
        raise ValueError("PAYLOAD")
    flags={k:payload.get(k) for k in ("research_only","approved_for_training","approved_for_live_use","trade_authorized")}
    if any(v is not None and type(v) is not bool for v in flags.values()):
        raise ValueError("FLAG_TYPE")
    if any(flags[k] is True for k in ("approved_for_training","approved_for_live_use","trade_authorized")):
        raise ValueError("UNEXPECTED_APPROVAL")
    return {"file":relative,"status":"INNER_SCHEMA_INSPECTED_NOT_APPROVED","sha256":digest,
            "bytes":len(raw),"flags":flags,"payload_schema":shape(payload),
            "embedded_payload_digest_not_verified":True}

def run(root):
    paths=list(REPAIR_PATHS)
    for name in FOLDERS:
        folder=root/name
        if folder.is_dir():
            if not folder.resolve().is_relative_to(root.resolve()):
                raise ValueError("PATH_ESCAPE")
            paths.extend(str(p.relative_to(root)).replace("\\","/") for p in sorted(folder.glob("*.json")) if p.is_file())
    if len(paths)>16:
        raise ValueError("REPAIR_FILE_COUNT_LIMIT")
    return {"status":"REPAIR_INNER_SCHEMA_AUDIT_COMPLETE","files":[inspect(root,p) for p in paths],
            "repair_values_joined":0,"historical_point_in_time_verified":False,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    print(json.dumps(run(p.parse_args().root),indent=2,allow_nan=False))
