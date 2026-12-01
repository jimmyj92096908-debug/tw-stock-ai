"""Explicit research-session extension; no independent exchange calendar claim."""
from datetime import date
import numpy as np
from scripts.v51_daily_bundle import read_marker,file_meta,sums_from_queue
from scripts.v51_continuation_seed import readback,read_bounded
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_mops_daily_score import digest,MANIFEST
from scripts.v51_daily_chip_research import normalize

BOOTSTRAP="2026-12-01"

def session_calendar(base,tail,signal):
    if (not isinstance(tail,list) or not 2<=len(tail)<=366
        or base[-1]!="2026-11-30" or base!=sorted(set(base))
        or tail[0]!=BOOTSTRAP or tail[-1]!=signal
        or any(not isinstance(d,str) or date.fromisoformat(d).isoformat()!=d
               or date.fromisoformat(d).weekday()>=5 for d in tail)
        or tail!=sorted(set(tail))):
        raise ValueError("SESSION_TAIL")
    return base+tail[:-1]

def load_prior(root,path,secret,calendar):
    lag=calendar[-1]
    marker=read_marker(root,path,secret)
    marker_meta=file_meta(root,path,MAX_STATE+100)
    proof=marker["technical_proof"]
    if (marker.get("signal_date")!=lag or marker.get("calendar_sha256")!=digest(calendar)
        or proof.get("signal_date")!=lag or proof.get("manifest_sha256")!=MANIFEST
        or proof.get("research_only") is not True):
        raise ValueError("SESSION_PARENT_DATE_OR_PROOF")
    artifacts=marker["artifacts"]
    chip_path=root/artifacts["chip"]["file"]
    state=open_state(read_bounded(chip_path,MAX_STATE+100),secret)
    queue=state["institutional_states"]
    chip=state["normalized_chip"]
    counts=marker["counts"]
    seed_sha=marker["technical_records_sha256"]
    if (state.get("date")!=lag or state.get("sessions")!=calendar[-20:]
        or state.get("research_only") is not True or state.get("seed_records_sha256")!=seed_sha
        or state.get("parent_chip_ciphertext_sha256")!=proof.get("parent_chip_ciphertext_sha256")
        or digest(queue)!=marker["next_chip_queue_sha256"]
        or digest(chip)!=marker["next_chip_normalized_sha256"]
        or len(queue)!=counts["queue_rows"] or len(chip)!=counts["next_chip_rows"]):
        raise ValueError("SESSION_PARENT_CHIP")
    sums=sums_from_queue(queue)
    records=[]
    reproduced=[]
    def receive(r):
        records.append(r)
        k=r["market"],r["stock_id"]
        if k in sums:
            z=normalize(np.asarray([v[1:] for v in r["raw20"]],dtype=np.int64),19,sums[k])
            if z is not None:
                reproduced.append([*k,list(z)])
    footer=readback(root/artifacts["technical"]["file"],secret,calendar,proof,
                    on_record=receive,expected_signal=lag)
    if (footer["seed_records_sha256"]!=seed_sha or footer["records"]!=counts["technical_rows"]
        or reproduced!=chip):
        raise ValueError("SESSION_PARENT_PARITY")
    if read_marker(root,path,secret)!=marker or file_meta(root,path,MAX_STATE+100)!=marker_meta:
        raise ValueError("SESSION_PARENT_CHANGED")
    return records,chip,queue,seed_sha,artifacts["chip"]["sha256"],marker_meta["sha256"]
