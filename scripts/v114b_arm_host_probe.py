"""V114B: minimal cross-host Base15 synthetic numerical probe.

Only Python and NumPy needed. Read two pinned private files, no market data,
secrets, repository imports, network, installation, cloud API or writes.
This is not full application portability or a cloud deployment acceptance.
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import shutil
import stat
import sys
import numpy as np

MODEL_SHA="58b67cf90c9550e1547bb3db5cd34dda900af90704e34fdc15334a536eaa8f8b"
REFERENCE_SHA="8d9270e1947b53277a0481cad872a434480b450a3f6fab05d9ac5256dacdd3db"
PROBE_SHA="312920e11509bc94b276b830cf345bc691e1df563ac1841baaef19ba9d1f88ac"
PARAM_PINS={5:"7f9f1ff62fb9059542cc0f9cfdf9df5d2f509e5e280bb55a46016fdd8ae9854b",
20:"bacfe7de779748befbcfa208261a80c3a1777aaf1ff652eb98d72cf631ae6e74"}
EPS=1e-12

def require(ok,code):
    if not ok:raise ValueError(code)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()

def read_pinned(path,sha):
    path=Path(path)
    info=path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink() and
        0<info.st_size<=1024*1024,"INPUT_SCOPE")
    with path.open("rb") as f:raw=f.read(1024*1024+1)
    require(len(raw)==info.st_size and hashlib.sha256(raw).hexdigest()==sha,"INPUT_PIN")
    return json.loads(raw.decode("utf-8-sig"))

def ranked_probe():
    x=np.asarray([[((i*17+j*13+i*j*3)%101-50)/50 for j in range(15)]
        for i in range(64)],dtype=float)
    return midrank(x)

def midrank(x):
    require(x.ndim==2 and min(x.shape)>0 and np.isfinite(x).all(),"RANK_INPUT")
    n=len(x);cols=[]
    for col in x.T:
        _,inverse,counts=np.unique(col,return_inverse=True,return_counts=True)
        ranks=(np.cumsum(counts)-counts+(counts-1)/2)[inverse]
        cols.append((2*ranks+1-n)/n)
    return np.column_stack(cols)

def score(x,p):
    require(set(p)=={"mean","scale","coefficients","intercept"},"PARAMETER_SCOPE")
    mu,sd,w=(np.asarray(p[k],dtype=float) for k in ("mean","scale","coefficients"))
    b=float(p["intercept"])
    require(all(z.shape==(15,) and np.isfinite(z).all() for z in (mu,sd,w))
        and (sd>0).all() and np.isfinite(b),"PARAMETER_VALUES")
    out=(x-mu)/sd@w+b
    require(np.isfinite(out).all(),"SCORE_VALUES")
    return out

def compare(current,reference):
    x=np.asarray(current,dtype=float);y=np.asarray(reference,dtype=float)
    require(x.shape==y.shape==(64,) and np.isfinite(x).all() and np.isfinite(y).all(),"PROBE_SHAPE")
    err=float(np.max(np.abs(x-y)))
    ranks=bool(np.array_equal(np.argsort(-x,kind="stable"),np.argsort(-y,kind="stable")))
    return {"max_absolute_difference":err,"rank_order_equal":ranks,"pass":err<=EPS and ranks}

def run(model_path,reference_path):
    model=read_pinned(model_path,MODEL_SHA)
    ref=read_pinned(reference_path,REFERENCE_SHA)
    require(model["status"]=="V113B_FROZEN_BASE15_RESEARCH_COMPLETE" and model["research_only"] is True
        and model["model_release"]=="BLOCKED" and model["trade_authorized"] is False
        and ref["status"]=="V114A_LOCAL_PREFLIGHT_COMPLETE" and ref["artifact_sha256"]==MODEL_SHA
        and ref["runtime"]["system"]=="Windows" and ref["runtime"]["machine"]=="AMD64"
        and ref["model_release"]=="BLOCKED" and ref["cloud_deployed"] is False
        and ref["synthetic_probe_sha256"]==PROBE_SHA==digest(ref["synthetic_probe_scores"]),"REFERENCE_SCOPE")
    require(model["python_version"]==ref["runtime"]["python"]=="3.11.5"
        and model["numpy_version"]==ref["runtime"]["packages"]["numpy"]=="2.4.6"
        and sys.version.split()[0]==model["python_version"] and np.__version__==model["numpy_version"],"RUNTIME_PIN")
    require([m["horizon"] for m in model["models"]]==[5,20],"HORIZONS")
    x=ranked_probe();results={}
    for m in model["models"]:
        h=m["horizon"];p=m["parameters"]
        require(digest(p)==m["parameter_sha256"]==PARAM_PINS[h],"PARAMETER_PIN")
        results[str(h)]=compare(score(x,p),ref["synthetic_probe_scores"][str(h)])
    parity=all(r["pass"] for r in results.values())
    arm=platform.system()=="Linux" and platform.machine().lower() in ("arm64","aarch64")
    return {"status":"V114B_SYNTHETIC_ARM_PROBE_PASS" if arm and parity else
        "V114B_LOCAL_PROBE_PASS" if parity else "V114B_NUMERIC_REVIEW",
        "system":platform.system(),"machine":platform.machine(),"python":sys.version.split()[0],
        "numpy":np.__version__,"horizons":results,"absolute_tolerance":EPS,
        "numeric_and_rank_parity":parity,"linux_arm_probe_pass":arm and parity,
        "model_sha256":MODEL_SHA,"reference_sha256":REFERENCE_SHA,
        "reference_probe_sha256":PROBE_SHA,"private_input_disk_free_bytes":shutil.disk_usage(Path(model_path).parent).free,
        "synthetic_rows_per_horizon":64,"full_dependency_manifest_verified":False,
        "full_historical_replay_verified":False,"provider_quota_verified":False,
        "cloud_deployed":False,"computer_off_acceptance_pass":False,"real_vaults_opened":0,
        "actual_predictions_issued":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifact",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True)
    opts=p.parse_args()
    result=run(opts.artifact,opts.reference)
    print(json.dumps(result,indent=2,allow_nan=False))
    if not result["numeric_and_rank_parity"]:raise SystemExit(2)

if __name__=="__main__":main()
