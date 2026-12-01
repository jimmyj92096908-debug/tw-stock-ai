"""Authenticated commit marker for three immutable research artifacts.

A marker is the admission point, not a claim that the filesystem has a
multi-file transaction. No marker is written until all content checks pass.
"""
import hashlib
from collections import Counter
from datetime import date
from pathlib import Path
import re
import numpy as np
from scripts.v51_continuation_seed import readback,MAX_FILE,_is_reparse,read_bounded,check_new_path
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_mops_daily_score import digest,score_rows,MANIFEST
from scripts.v51_daily_chip_research import normalize
from scripts.v51_full_scope_technical import join_features,coverage_gate

ROLES=("archive","technical","chip")

def file_meta(root,path,limit):
    if (path.parent.resolve()!=root.resolve() or path.suffix!=".v51seed"
        or any(_is_reparse(p) for p in (path,*path.parents))):
        raise ValueError("BUNDLE_PATH")
    before=path.stat()
    if not 0<before.st_size<=limit:
        raise ValueError("BUNDLE_SIZE")
    h=hashlib.sha256()
    n=0
    with path.open("rb") as f:
        for b in iter(lambda:f.read(65536),b""):
            n+=len(b)
            if n>limit:
                raise ValueError("BUNDLE_SIZE")
            h.update(b)
    after=path.stat()
    if (n!=before.st_size or before.st_size!=after.st_size
        or before.st_mtime_ns!=after.st_mtime_ns or before.st_ino!=after.st_ino):
        raise ValueError("BUNDLE_FILE_CHANGED")
    return {"file":path.name,"bytes":n,"sha256":h.hexdigest()}

def sums_from_queue(queue):
    if not isinstance(queue,list) or not 0<len(queue)<=4000:
        raise ValueError("BUNDLE_QUEUE")
    sums={}
    previous=None
    for m,s,q in queue:
        k=m,s
        if (m not in ("twse","tpex") or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s)
            or s in ("1589","1808") or (previous is not None and k<=previous)
            or not isinstance(q,list) or not 1<=len(q)<=20
            or any(not isinstance(v,list) or len(v)!=3 or any(type(x) is not int or abs(x)>10**13 for x in v) for v in q)):
            raise ValueError("BUNDLE_QUEUE_ROW")
        previous=k
        if len(q)==20:
            sums[k]=tuple(sum(v[j] for v in q) for j in range(3))
    return sums

def verify_payloads(calendar,manifest,prior_chip,report,archive,state,records,footer):
    signal=calendar[-1]
    if len(calendar)<241 or calendar!=sorted(set(calendar)) or date.fromisoformat(signal).isoformat()!=signal:
        raise ValueError("BUNDLE_CALENDAR")
    if (report.get("status")!="DAILY_RESEARCH_AND_BOTH_NEXT_STATES_ENCRYPTED"
        or report.get("signal_date")!=signal or report.get("chip_reference_date")!=calendar[-2]
        or report.get("manifest_sha256")!=MANIFEST or report.get("model_release")!="BLOCKED"
        or report.get("research_coverage_gate_passed") is not True
        or report.get("trade_authorized") is not False or report.get("prospective_holdout_started") is not False
        or any(report.get(k)!=0 for k in ("new_predictions_issued","model_fit_runs","production_neon_writes","line_messages_sent"))):
        raise ValueError("BUNDLE_REPORT")
    if any(report.get(k) is not True for k in ("archive_authenticated_readback","next_technical_seed_authenticated","next_chip_state_authenticated")):
        raise ValueError("BUNDLE_AUTH_FLAGS")
    proof=report["next_technical_seed_proof"]
    source=report["source_receipts"]
    chip_source=report["next_chip_source_receipts"]
    if (len(source)!=7 or len({(r["market"],r["kind"]) for r in source})!=7
        or any(r.get("date")!=signal or r.get("status")=="BLOCKED" for r in source)
        or len(chip_source)!=2 or {r["market"] for r in chip_source}!={"twse","tpex"}
        or any(r.get("date")!=signal or r.get("status")!="ARITHMETIC_CANDIDATE" for r in chip_source)):
        raise ValueError("BUNDLE_SOURCE_ROSTER")
    if (proof.get("signal_date")!=signal or proof.get("manifest_sha256")!=MANIFEST
        or proof.get("research_only") is not True or proof.get("source_receipts_sha256")!=digest(source)
        or footer["proof"]!=proof or footer["seed_records_sha256"]!=report["next_technical_seed_records_sha256"]
        or footer["records"]!=report["next_technical_seed_records"] or footer["issuer_counts"]!=report["next_technical_seed_issuers"]):
        raise ValueError("BUNDLE_TECH_PROOF")
    if (archive.get("archive_type")!="LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED"
        or archive.get("signal_date")!=signal or archive.get("chip_reference_date")!=calendar[-2]
        or archive.get("manifest_sha256")!=MANIFEST
        or archive.get("technical_seed_records_sha256")!=proof["parent_seed_records_sha256"]
        or archive.get("chip_ciphertext_sha256")!=proof["parent_chip_ciphertext_sha256"]
        or archive.get("source_receipts")!=source or archive.get("trade_authorized") is not False
        or archive.get("prospective_holdout_started") is not False):
        raise ValueError("BUNDLE_ARCHIVE_BINDING")
    technical=[[r["market"],r["stock_id"],signal,r["technical"]] for r in records]
    if (len(technical)!=report["technical_rows"] or digest(technical)!=proof["technical_extension_sha256"]
        or digest(technical)!=report["technical_sha256"]):
        raise ValueError("BUNDLE_TECH_DIGEST")
    joined=join_features(technical,prior_chip,signal=signal)
    if (not coverage_gate(joined,prior_chip) or archive["feature_rows"]!=[list(r) for r in joined]
        or len(joined)!=report["joined_rows"] or digest(joined)!=report["joined_sha256"]
        or digest(joined)!=proof["joined_feature_sha256"]):
        raise ValueError("BUNDLE_FEATURE_PARITY")
    scores=score_rows(manifest["models"],joined)
    if (scores!=archive["scores"] or digest(scores)!=proof["research_scores_sha256"]
        or digest(scores)!=report["research_scores_sha256"] or sum(map(len,scores.values()))!=report["research_score_rows"]):
        raise ValueError("BUNDLE_SCORE_PARITY")
    if (state.get("date")!=signal or state.get("sessions")!=calendar[-20:]
        or state.get("sessions")!=report["next_chip_sessions"]
        or state.get("seed_records_sha256")!=footer["seed_records_sha256"]
        or state.get("parent_chip_ciphertext_sha256")!=proof["parent_chip_ciphertext_sha256"]
        or state.get("source_receipts")!=chip_source or state.get("research_only") is not True):
        raise ValueError("BUNDLE_CHIP_BINDING")
    queue=state["institutional_states"]
    sums=sums_from_queue(queue)
    if (len(queue)!=report["next_chip_queue_rows"] or digest(queue)!=report["next_chip_queue_sha256"]
        or dict(Counter(m for m,s in sums))!=report["next_chip_strict20_by_market"]):
        raise ValueError("BUNDLE_QUEUE_PARITY")
    chip=[]
    for r in records:
        k=r["market"],r["stock_id"]
        if k in sums:
            z=normalize(np.asarray([v[1:] for v in r["raw20"]],dtype=np.int64),19,sums[k])
            if z is not None:
                chip.append([*k,list(z)])
    if (chip!=state["normalized_chip"] or digest(chip)!=report["next_chip_normalized_sha256"]
        or len(chip)!=report["next_chip_normalized_rows"]
        or dict(Counter(r[0] for r in chip))!=report["next_chip_normalized_by_market"]):
        raise ValueError("BUNDLE_CHIP_PARITY")
    return {"technical_rows":len(technical),"joined_rows":len(joined),
            "score_rows":sum(map(len,scores.values())),"queue_rows":len(queue),"next_chip_rows":len(chip)}

def complete(root,secret,calendar,manifest,prior_chip,report,archive_path,technical_path,chip_path,marker_path):
    paths=[archive_path,technical_path,chip_path]
    if (len({p.resolve() for p in paths+[marker_path]})!=4
        or marker_path.parent.resolve()!=root.resolve()):
        raise ValueError("BUNDLE_DISTINCT_PATHS")
    check_new_path(marker_path)
    limits=[MAX_STATE+100,MAX_FILE,MAX_STATE+100]
    meta={role:file_meta(root,p,limit) for role,p,limit in zip(ROLES,paths,limits)}
    for role,field in (("archive","archive"),("chip","next_chip_state"),("technical","next_technical_seed")):
        if meta[role]["file"]!=report[field+"_file"]:
            raise ValueError("BUNDLE_FILE_NAME")
    if (meta["archive"]["sha256"]!=report["archive_ciphertext_sha256"]
        or meta["chip"]["sha256"]!=report["next_chip_ciphertext_sha256"]
        or meta["chip"]["bytes"]!=report["next_chip_state_bytes"]
        or meta["technical"]["bytes"]!=report["next_technical_seed_bytes"]):
        raise ValueError("BUNDLE_FILE_HASH")
    archive=open_state(read_bounded(archive_path,MAX_STATE+100),secret)
    state=open_state(read_bounded(chip_path,MAX_STATE+100),secret)
    records=[]
    footer=readback(technical_path,secret,calendar,report["next_technical_seed_proof"],
                    on_record=records.append,expected_signal=calendar[-1])
    counts=verify_payloads(calendar,manifest,prior_chip,report,archive,state,records,footer)
    if any(file_meta(root,p,limit)!=meta[role] for role,p,limit in zip(ROLES,paths,limits)):
        raise ValueError("BUNDLE_FILE_CHANGED")
    marker={"schema":"V51_RESEARCH_BUNDLE_COMMIT_V1","signal_date":calendar[-1],
            "calendar_sha256":digest(calendar),"manifest_sha256":MANIFEST,
            "artifacts":meta,"technical_proof":footer["proof"],"technical_records_sha256":footer["seed_records_sha256"],
            "next_chip_queue_sha256":report["next_chip_queue_sha256"],
            "next_chip_normalized_sha256":report["next_chip_normalized_sha256"],
            "counts":counts,"report_sha256_before_marker":digest(report),
            "research_only":True,"trade_authorized":False,"prospective_holdout_started":False}
    sha=seal(marker_path,secret,marker)
    return marker,sha

def read_marker(root,path,secret):
    meta=file_meta(root,path,MAX_STATE+100)
    marker=open_state(read_bounded(path,MAX_STATE+100),secret)
    if (marker.get("schema")!="V51_RESEARCH_BUNDLE_COMMIT_V1" or marker.get("research_only") is not True
        or marker.get("trade_authorized") is not False or marker.get("prospective_holdout_started") is not False
        or marker.get("manifest_sha256")!=MANIFEST or set(marker.get("artifacts",{}))!=set(ROLES)):
        raise ValueError("BUNDLE_MARKER")
    names=[]
    for role,limit in zip(ROLES,(MAX_STATE+100,MAX_FILE,MAX_STATE+100)):
        r=marker["artifacts"][role]
        name=r["file"]
        if not isinstance(name,str) or Path(name).name!=name or name in names or name==path.name:
            raise ValueError("BUNDLE_MARKER_PATH")
        names.append(name)
        if file_meta(root,root/name,limit)!=r:
            raise ValueError("BUNDLE_MARKER_ARTIFACT_DRIFT")
    if file_meta(root,path,MAX_STATE+100)!=meta:
        raise ValueError("BUNDLE_MARKER_CHANGED")
    return marker
