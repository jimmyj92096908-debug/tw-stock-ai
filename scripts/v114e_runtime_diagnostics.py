"""V114E read-only destination diagnostics, before any credential enrollment.

Run on a previously unpacked private V114B input directory. In particular,
a failed V114B destination replay leaves its files in place for this check.
Never alter a pinned source, dependency, manifest, or tolerance to pass it.
"""
import argparse
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import re
import sys

DEPENDENCIES=("numpy","pandas","pyarrow","cryptography","requests",
    "python-dateutil","psycopg","tzdata")

def environment():
    versions={}
    for name in DEPENDENCIES:
        try:versions[name]=metadata.version(name)
        except metadata.PackageNotFoundError:versions[name]=None
    return {"platform":platform.system(),"architecture":platform.machine(),
        "python_version":sys.version.split()[0],"dependency_versions":versions}

def bindings():
    from scripts import v114b_portable_bundle as b
    return b

def source_checks(v,artifact):
    mods=(v.b,v.a,v.c,v.d,sys.modules[v.c.cross_rank.__module__])
    expected=artifact["selected_source_sha256"]
    names=[Path(m.__file__).name for m in mods]
    v.require(len(names)==len(set(names)) and set(names)==set(expected),"SOURCE_PIN_ROSTER")
    result=[]
    for mod in mods:
        path=Path(mod.__file__)
        raw=path.read_bytes()
        actual=hashlib.sha256(raw).hexdigest()
        lf=raw.replace(b"\r\n",b"\n")
        crlf=lf.replace(b"\n",b"\r\n")
        pin=expected[path.name]
        result.append({"file":path.name,"expected_sha256":pin,"actual_sha256":actual,
            "exact_match":actual==pin,
            "lf_conversion_would_match":hashlib.sha256(lf).hexdigest()==pin,
            "crlf_conversion_would_match":hashlib.sha256(crlf).hexdigest()==pin})
    return sorted(result,key=lambda r:r["file"])

def diagnose(root):
    report={**environment(),"status":"V114E_RUNTIME_REVIEW_REQUIRED",
        "stage":"IMPORT","archive_inputs_verified":False,
        "runtime_version_exact":False,"source_bytes_exact":False,
        "historical_inference_exact_replay":False,"source_checks":[],
        "credentials_opened":False,"network_requested":False,
        "scheduler_enabled":False,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,
        "model_release":"BLOCKED"}
    try:
        b=bindings();a=b.a;v=a.v
        report["stage"]="MANIFEST"
        path=a.m.safe_file(root/b.MANIFEST_NAME,root)
        v.require(path.stat().st_size<=b.MAX_MANIFEST,"MANIFEST_SIZE")
        manifest=b.parse_manifest(path.read_bytes())
        report["stage"]="INPUT_BYTES"
        v.require(a.inventory(root)==manifest["files"],"PORTABLE_INPUT_DRIFT")
        report["archive_inputs_verified"]=True
        report["stage"]="ARTIFACT"
        artifact=v.c.b.a.pinned(root/a.o.NAMES["artifact"],v.ARTIFACT_SHA,v.b.MAX_ARTIFACT)
        v.verify_artifact(artifact)
        report["stage"]="RUNTIME_VERSION"
        report["expected_python_version"]=artifact["python_version"]
        report["expected_numpy_version"]=artifact["numpy_version"]
        report["actual_numpy_version"]=v.np.__version__
        report["runtime_version_exact"]=(artifact["python_version"]==sys.version.split()[0]
            and artifact["numpy_version"]==v.np.__version__)
        # Report source checks even when numerical runtime is incompatible.
        report["source_checks"]=source_checks(v,artifact)
        report["source_bytes_exact"]=all(r["exact_match"] for r in report["source_checks"])
        v.require(report["runtime_version_exact"],"RESEARCH_RUNTIME_VERSION")
        report["stage"]="SOURCE_BYTES"
        v.require(report["source_bytes_exact"],"RESEARCH_SOURCE_PIN")
        report["stage"]="FULL_REPLAY"
        a.verify(root,manifest)
        v.require(b.f.file_sha(path)==b.MANIFEST_SHA,"MANIFEST_CHANGED")
        report["historical_inference_exact_replay"]=True
        report["historical_feature_rows"]=manifest["historical_feature_rows"]
        report["historical_score_rows"]=manifest["historical_score_rows"]
        report["status"]="V114E_RUNTIME_EXACT_REPLAY_COMPLETE"
        report["stage"]="COMPLETE"
    except Exception as exc:
        report["error_type"]=type(exc).__name__
        # Only short machine-readable guard codes, never arbitrary exception text.
        if isinstance(exc,ValueError) and re.fullmatch(r"[A-Z0-9_]{1,80}",str(exc)):
            report["error_code"]=str(exc)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    x=p.parse_args();r=diagnose(x.root.absolute())
    print(json.dumps(r,indent=2,allow_nan=False))
    return 0 if r["status"]=="V114E_RUNTIME_EXACT_REPLAY_COMPLETE" else 2

if __name__=="__main__":raise SystemExit(main())
