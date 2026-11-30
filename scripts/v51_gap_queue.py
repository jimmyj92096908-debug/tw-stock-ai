"""Freeze the owner-observed gap keys, not prices or trading approval."""
from collections import Counter,defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_issuer_depth import EXPECTED_HASH,EXPECTED_DAYS
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED

NAME="v51-gap-queue-20261127.json"
EXPECTED={"twse":1203,"tpex":2176}
BASELINE={"twse":1092504,"tpex":686238}
MAX_BYTES=500_000

def digest(keys):
    return hashlib.sha256(json.dumps(keys,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()

def validate(obj):
    if not isinstance(obj,dict) or obj.get("schema_version")!=1 or obj.get("research_only") is not True or obj.get("model_release")!="BLOCKED" or obj.get("reference_sha256")!=EXPECTED_HASH or obj.get("baseline_rows")!=BASELINE:
        raise ValueError("QUEUE_SCOPE")
    keys=obj.get("keys")
    if not isinstance(keys,list) or len(keys)!=sum(EXPECTED.values()):
        raise ValueError("QUEUE_COUNT")
    counts=Counter()
    prev=None
    for k in keys:
        if not isinstance(k,list) or len(k)!=3:
            raise ValueError("QUEUE_KEY")
        m,s,d=k
        if m not in EXPECTED or not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s) or s in EXCLUDED or not isinstance(d,str):
            raise ValueError("QUEUE_IDENTITY")
        day=date.fromisoformat(d)
        if day.isoformat()!=d or not date(2021,11,23)<=day<=date(2026,11,27) or day.weekday()>=5:
            raise ValueError("QUEUE_DATE")
        if prev is not None and k<=prev:
            raise ValueError("QUEUE_ORDER")
        prev=k
        counts[m]+=1
    if dict(counts)!=EXPECTED or obj.get("keys_sha256")!=digest(keys):
        raise ValueError("QUEUE_DIGEST_OR_COUNTS")
    return keys

def freeze(root,gaps,calendar,markets):
    if len(calendar)!=EXPECTED_DAYS or digest(calendar)!=EXPECTED_HASH:
        raise ValueError("QUEUE_CALENDAR")
    if {m:markets[m]["unique_nonconflicting_candidates"] for m in EXPECTED}!=BASELINE:
        raise ValueError("QUEUE_BASELINE")
    keys=sorted([m,s,d] for (m,d),codes in gaps.items() for s in codes)
    if any(k[2] not in set(calendar) for k in keys):
        raise ValueError("QUEUE_NONSESSION")
    obj={"schema_version":1,"research_only":True,"model_release":"BLOCKED",
         "reference_sha256":EXPECTED_HASH,"baseline_rows":BASELINE,
         "keys":keys,"keys_sha256":digest(keys)}
    validate(obj)
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("QUEUE_ROOT")
    p=root/NAME
    if p.exists() or p.is_symlink():
        if load(root)!=obj:
            raise ValueError("EXISTING_QUEUE_DIFFERS")
        status="EXISTING_QUEUE_MATCH"
    else:
        with p.open("x",encoding="utf-8") as f:
            json.dump(obj,f,ensure_ascii=True,separators=(",",":"))
        status="QUEUE_SAVED"
    return {"status":status,"file":NAME,"keys":len(keys),"keys_sha256":obj["keys_sha256"],
            "counts":EXPECTED,"approved_new_rows":0,"model_release":"BLOCKED"}

def load(root):
    p=Path(root)/NAME
    if not p.is_file() or _is_reparse(p) or p.stat().st_size>MAX_BYTES:
        raise ValueError("QUEUE_FILE")
    obj=json.loads(p.read_text(encoding="utf-8"))
    validate(obj)
    return obj

def plan(keys,limit=12):
    if type(limit) is not int or not 1<=limit<=12:
        raise ValueError("PILOT_LIMIT")
    targets=defaultdict(set)
    for m,s,d in keys:
        if m=="twse":
            targets[(s,d[:7])].add(d)
    return [(s,m,sorted(ds)) for (s,m),ds in sorted(targets.items(),key=lambda x:(-len(x[1]),x[0]))[:limit]]
