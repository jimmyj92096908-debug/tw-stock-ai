"""V114A: read-only cloud portability and private-storage preflight.

No cloud account, deployment, real vault unlock, market connection, package
installation or external writes. Runs a fixed artificial inference probe using
the pinned local research model, and offline replay/crypto smoke tests.
"""
import argparse
import hashlib
import importlib.metadata as md
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import sys
import time
import numpy as np
from scripts import v113c_frozen_inference_research as v
from scripts import v112m_multi_monitor_console as m
from scripts import twse_archive_key_vault as vault

require=v.require
PACKAGES=("numpy","pandas","requests","pyarrow","python-dateutil","psycopg","psycopg-binary","cryptography","websocket-client")
# Planning scenario only: not a provider quotation or quota check.
DISK_BUDGET=200_000_000_000
SYSTEM_RESERVE=50_000_000_000
MAX_FILES=500_000
MAX_DIRS=100_000
EPS=1e-12

def git_marker(path):
    # A worktree has a .git file; a checkout has a .git directory. Do not
    # follow even a dangling .git symlink, and do not suppress access errors.
    try:(path/".git").lstat()
    except FileNotFoundError:return False
    return True

def private_root(path):
    q=Path(path).absolute()
    require(not any(v.p._is_reparse(x) or not x.is_dir() or git_marker(x)
        for x in (q,*q.parents)),"PRIVATE_SCOPE")
    return q

def inventory(root):
    root=private_root(root)
    totals={"regular_files":0,"directories":0,"logical_bytes":0,
        "encrypted_archive_bytes":0,"reparse_entries_skipped":0,"other_entries_skipped":0,
        "nested_repository_subtrees_excluded":0}
    def failed(_):raise ValueError("INVENTORY_READ_ERROR")
    for folder,dirs,files in os.walk(root,followlinks=False,onerror=failed):
        totals["directories"]+=1
        require(totals["directories"]<=MAX_DIRS,"DIRECTORY_CAP")
        for name in list(dirs):
            q=Path(folder)/name
            if v.p._is_reparse(q):
                dirs.remove(name);totals["reparse_entries_skipped"]+=1
            elif git_marker(q):
                # Never descend into, inspect contents of or migrate this subtree.
                dirs.remove(name);totals["nested_repository_subtrees_excluded"]+=1
        for name in files:
            q=Path(folder)/name
            if v.p._is_reparse(q):
                totals["reparse_entries_skipped"]+=1;continue
            info=q.lstat()
            if not stat.S_ISREG(info.st_mode):
                totals["other_entries_skipped"]+=1;continue
            totals["regular_files"]+=1
            require(totals["regular_files"]<=MAX_FILES,"FILE_CAP")
            totals["logical_bytes"]+=info.st_size
            if q.suffix.lower() in (".twseenc",".v51enc",".v51fenc"):
                totals["encrypted_archive_bytes"]+=info.st_size
    included_complete=not (totals["reparse_entries_skipped"] or totals["other_entries_skipped"])
    return {**totals,"inventory_complete_for_included_regular_files":included_complete,
        "inventory_complete_for_regular_files":bool(included_complete and not totals["nested_repository_subtrees_excluded"]),
        "inventory_scope":"PRIVATE_ROOT_EXCLUDING_NESTED_GIT_SUBTREES",
        "excluded_repository_bytes_measured":False,
        "excluded_repository_data_require_separate_review":bool(totals["nested_repository_subtrees_excluded"]),
        "local_disk_free_bytes":shutil.disk_usage(root).free,
        "file_contents_read_for_inventory":0,"filenames_exported":0,
        "includes_environment_and_redundant_reports":True}

def capacity(inv):
    n=inv["logical_bytes"]
    require(type(n) is int and n>=0,"INVENTORY_BYTES")
    projected=SYSTEM_RESERVE+2*n
    return {"planning_disk_budget_bytes":DISK_BUDGET,"system_and_temp_reserve_bytes":SYSTEM_RESERVE,
        "private_data_copy_count":2,"projected_logical_bytes":projected,
        "remaining_scenario_bytes":DISK_BUDGET-projected,
        "within_disk_scenario":bool(inv["inventory_complete_for_regular_files"] and projected<=DISK_BUDGET),
        "included_scope_within_disk_scenario":bool(inv["inventory_complete_for_included_regular_files"] and projected<=DISK_BUDGET),
        "projection_excludes_unmeasured_repository_subtrees":bool(inv["nested_repository_subtrees_excluded"]),
        "provider_quota_verified":False,"migration_manifest_verified":False}

def versions():
    out={}
    for name in PACKAGES:
        try:out[name]=md.version(name)
        except md.PackageNotFoundError:out[name]=None
    return out

def inference_probe(models):
    # Fixed synthetic numeric input, independent of dates, real securities and RNG.
    x=np.asarray([[((i*17+j*13+i*j*3)%101-50)/50 for j in range(15)]
        for i in range(64)],dtype=float)
    ranked=v.c.cross_rank(x)
    return {str(h):v.b.score_ranked(ranked,models[h]).tolist() for h in (5,20)}

def compare_probe(current,reference):
    require(set(current)==set(reference)=={"5","20"},"PROBE_HORIZONS")
    out={}
    for h in ("5","20"):
        x=np.asarray(current[h],dtype=float);y=np.asarray(reference[h],dtype=float)
        require(x.shape==y.shape==(64,) and np.isfinite(x).all() and np.isfinite(y).all(),"PROBE_SHAPE")
        # Rank ties use fixed input index; near ties may legitimately require review.
        err=float(np.max(np.abs(x-y)))
        parity=bool(np.array_equal(np.argsort(-x,kind="stable"),np.argsort(-y,kind="stable")))
        out[h]={"max_absolute_difference":err,"rank_order_equal":parity,"within_tolerance":err<=EPS}
    return {"horizons":out,"absolute_tolerance":EPS,
        "numeric_and_rank_parity":all(q["within_tolerance"] and q["rank_order_equal"] for q in out.values())}

def crypto_probe():
    # Entirely disposable synthetic key and passphrase. Never open the real vault.
    key=bytes(range(32));phrase="synthetic-v114a-only-credential"
    blob=vault._encode_vault(key,phrase)
    require(vault._open_vault(blob,phrase)==key,"CRYPTO_ROUNDTRIP")
    try:vault._open_vault(blob,phrase+"-wrong")
    except ValueError:return True
    raise ValueError("CRYPTO_WRONG_PASSWORD_ACCEPTED")

def runtime():
    return {"system":platform.system(),"machine":platform.machine(),"python":sys.version.split()[0],
        "packages":versions(),"logical_cpus":os.cpu_count(),
        "linux_arm64":platform.system()=="Linux" and platform.machine().lower() in ("aarch64","arm64")}

def build(root,artifact):
    started=time.monotonic()
    root=private_root(root);artifact=Path(artifact).absolute()
    require(artifact.parent==root and not v.p._is_reparse(artifact),"ARTIFACT_SCOPE")
    model,params=v.load(artifact)
    inv=inventory(root);cap=capacity(inv)
    probe=inference_probe(params)
    require(compare_probe(probe,probe)["numeric_and_rank_parity"],"PROBE_SELF_CHECK")
    replay=m.selfcheck()
    require(replay["status"]=="V112M_OFFLINE_MULTI_CONSOLE_READY" and replay["segments"]==2
        and replay["logical_reconnects"]==1 and replay["live_connections"]==0,"REPLAY_PARITY")
    require(crypto_probe(),"CRYPTO_PROBE")
    return {"status":"V114A_LOCAL_PREFLIGHT_COMPLETE","runtime":runtime(),
        "inventory":inv,"capacity_scenario":cap,"artifact_sha256":v.ARTIFACT_SHA,
        "selected_source_hashes_verified":True,"model_runtime_version_pin_pass":True,
        "synthetic_probe_scores":probe,"synthetic_probe_sha256":v.a.digest(probe),
        "synthetic_crypto_roundtrip_pass":True,"synthetic_multisymbol_replay_pass":True,
        "elapsed_seconds":round(time.monotonic()-started,3),
        "linux_arm_cross_host_parity_verified":False,"full_training_memory_peak_measured":False,
        "full_dependency_manifest_verified":False,"unattended_real_key_custody_verified":False,
        "official_trading_calendar_service_verified":False,"full_session_live_feed_verified":False,
        "cloud_deployed":False,"computer_off_acceptance_pass":False,"model_fit_runs":0,
        "real_vaults_opened":0,"actual_predictions_issued":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,required=True)
    ap.add_argument("--artifact",type=Path,required=True)
    opts=ap.parse_args()
    print(json.dumps(build(opts.root,opts.artifact),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
