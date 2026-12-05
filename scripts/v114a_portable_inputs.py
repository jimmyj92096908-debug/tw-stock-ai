"""V114A: portable, allowlisted H8/H9 research inputs.

No copying, network, credentials, scheduler activation or production writes.
The manifest is deterministic and can be verified on a separately provisioned
host. Exact replay is required; ARM floating-point differences are not waived.
"""
import argparse
import json
from pathlib import Path
import platform
import sys
import numpy as np
from scripts import v113h11_standby_scheduler as standby

m=standby.m;b=m.b;h=b.h;o=b.o;v=b.v;f=b.f;require=b.require
STANDBY_NAME="v113h11-standby-plan-20261205-173944-550.json"
STANDBY_SHA="0e2843df4625ac7eede3f7402a7ebaa05437397653355f41dca131bac6efec6c"
KIND="V114A_PORTABLE_RESEARCH_INPUTS_ONLY"

def names():
    paths=o.NAMES
    files=[n for k,n in paths.items() if k not in ("sources","checkpoint")]
    files.extend([h.c.PARENT_NAME,h.PARENT_NAME,b.l.PARENT_NAME,b.s.PARENT_NAME,b.PARENT_NAME,m.PARENT_NAME])
    files.append(paths["sources"]+"/report.json")
    jobs=h.intake.w.jobs()
    require(len(jobs)==45,"SOURCE_JOB_COUNT")
    for key in jobs:
        for suffix in (".receipt.json",".response.json"):
            files.append(paths["sources"]+"/"+"-".join(key)+suffix)
    files.extend(paths["checkpoint"]+"/"+n for n in ("report.json","technical.v51seed","institutional.v51seed"))
    require(len(files)==108 and len(set(files))==108,"PORTABLE_FILE_COUNT")
    return sorted(files)

def inventory(root):
    for q in (root,*root.parents):o.safe_dir(q)
    rows=[]
    for rel in names():
        q=m.safe_file(root/rel,root)
        size=q.stat().st_size
        require(0<size<=128*1024*1024,"PORTABLE_FILE_SIZE")
        pin=f.file_sha(q)
        require(q.stat().st_size==size,"PORTABLE_FILE_CHANGED")
        rows.append({"relative_path":rel,"bytes":size,"sha256":pin})
    return rows

def verified_manifest(root):
    rows=inventory(root)
    _,base,_,_,_,_,synthetic=b.preflight(root)
    m.parent(root)
    require(rows==inventory(root),"INPUTS_CHANGED_DURING_REPLAY")
    return {"kind":KIND,"files":rows,"file_count":len(rows),
        "total_bytes":sum(r["bytes"] for r in rows),"files_sha256":v.a.digest(rows),
        "artifact_sha256":v.ARTIFACT_SHA,"checkpoint_marker_sha256":h.x.MARKER_SHA,
        "historical_inference_exact_replay":base["historical_inference_exact_replay"],
        "historical_feature_rows":base["historical_feature_rows"],
        "historical_score_rows":base["historical_score_rows"],
        "synthetic_windows_sha256":synthetic["synthetic_windows_sha256"],
        "synthetic_books_sha256":synthetic["synthetic_books_sha256"],
        "credentials_included":False,"master_archive_included":False,
        "checkpoint_authenticated":False,"scheduler_activation_authorized":False,
        "trade_authorized":False,"model_release":"BLOCKED"}

def source_gate(root):
    standby.preflight(root)
    r=v.c.b.a.pinned(m.safe_file(root/STANDBY_NAME,root),STANDBY_SHA,1024*1024)
    require(r["status"]=="V113H11_STANDBY_PLAN_COMPLETE"
        and r["plan"]==standby.PLAN and r["schedule"]==m.schedule()
        and r["scheduler_installed"] is False and r["model_release"]=="BLOCKED","STANDBY_PLAN_SCOPE")

def verify(root,manifest):
    expected=verified_manifest(root)
    require(manifest==expected,"PORTABLE_MANIFEST_DRIFT")
    return expected

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--output",type=Path)
    group.add_argument("--verify-manifest",type=Path)
    z=p.parse_args();root=z.root.absolute()
    if z.output:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not m.present(out),"OUTPUT_SCOPE")
        source_gate(root)
        manifest=verified_manifest(root)
        o.write(out,manifest)
        pin=f.file_sha(out)
    else:
        path=z.verify_manifest.absolute()
        for q in path.parents:o.safe_dir(q)
        require(path.is_file() and not v.p._is_reparse(path),"MANIFEST_SCOPE")
        pin=f.file_sha(path)
        manifest=verify(root,o.read(path,1024*1024))
        require(f.file_sha(path)==pin,"MANIFEST_CHANGED")
    report={k:val for k,val in manifest.items() if k!="files"}
    print(json.dumps({**report,"status":"V114A_PORTABLE_INPUTS_VERIFIED",
        "manifest_sha256":pin,"platform":platform.system(),"architecture":platform.machine(),
        "python_version":platform.python_version(),"numpy_version":np.__version__,
        "network_requested":False,"real_vaults_opened":0,"scheduler_enabled":False,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0},indent=2,allow_nan=False))

if __name__=="__main__":main()
