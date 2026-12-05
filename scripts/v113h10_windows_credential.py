"""V113H.10 Windows current-user DPAPI custody for continuation-only key.

Default preflight uses only random synthetic keys. Explicit provision is separate
and authenticates the pinned checkpoint first. No master archive key or password
is persisted. No scheduled task installed. Windows only; never copy to cloud.
Same-user processes may decrypt this credential, so it is not an HSM.
"""
import argparse
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import secrets
import sys
from scripts import v113h9_schedule_monitor as m

b=m.b;h=m.h;o=m.o;v=m.v;f=m.f;require=m.require
PARENT_NAME="v113h9-schedule-monitor-20261205-163253-206.json"
PARENT_SHA="b6043436dda4224db27a65d28c92bf4612cfb106b8867047c35d54ae553204c4"
KIND="V113H10_WINDOWS_CONTINUATION_ONLY"
ENTROPY=(KIND+"|"+h.x.MARKER_SHA+"|"+v.ARTIFACT_SHA).encode("ascii")
NAME="v113h10-continuation.dpapi.json"
MAX_BLOB=16384

class Blob(ctypes.Structure):
    _fields_=[("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_ubyte))]

def native(data,*,decrypt=False,entropy=ENTROPY):
    require(sys.platform=="win32","WINDOWS_DPAPI_REQUIRED")
    require(type(data) is bytes and 0<len(data)<=MAX_BLOB and type(entropy) is bytes and entropy,"DPAPI_INPUT")
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    ptr=ctypes.POINTER(Blob)
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[ptr,ctypes.c_void_p if decrypt else wintypes.LPCWSTR,ptr,
        ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ptr]
    fn.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    data_buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    ent_buf=(ctypes.c_ubyte*len(entropy)).from_buffer_copy(entropy)
    src=Blob(len(data),ctypes.cast(data_buf,ctypes.POINTER(ctypes.c_ubyte)))
    ent=Blob(len(entropy),ctypes.cast(ent_buf,ctypes.POINTER(ctypes.c_ubyte)))
    dst=Blob()
    try:
        # UI forbidden; deliberately do NOT set LOCAL_MACHINE.
        if not fn(ctypes.byref(src),None,ctypes.byref(ent),None,None,1,ctypes.byref(dst)):
            raise ValueError("DPAPI_OPERATION_FAILED")
        require(0<dst.cbData<=MAX_BLOB and bool(dst.pbData),"DPAPI_OUTPUT")
        return ctypes.string_at(dst.pbData,dst.cbData)
    finally:
        ctypes.memset(data_buf,0,len(data))
        if bool(dst.pbData):
            if dst.cbData:ctypes.memset(dst.pbData,0,dst.cbData)
            kernel.LocalFree(ctypes.cast(dst.pbData,ctypes.c_void_p))

def protect(secret):
    require(type(secret) is bytes and len(secret)==32,"CONTINUATION_KEY_SCOPE")
    body=native(secret)
    return {"kind":KIND,"checkpoint_marker_sha256":h.x.MARKER_SHA,
        "artifact_sha256":v.ARTIFACT_SHA,"scope":"CURRENT_USER",
        "ciphertext_b64":base64.b64encode(body).decode("ascii")}

def recover(obj):
    require(set(obj)=={"kind","checkpoint_marker_sha256","artifact_sha256","scope","ciphertext_b64"}
        and obj["kind"]==KIND and obj["checkpoint_marker_sha256"]==h.x.MARKER_SHA
        and obj["artifact_sha256"]==v.ARTIFACT_SHA and obj["scope"]=="CURRENT_USER",
        "CREDENTIAL_BINDING")
    text=obj["ciphertext_b64"]
    require(type(text) is str and 0<len(text)<=4*((MAX_BLOB+2)//3),"CREDENTIAL_SIZE")
    try:raw=base64.b64decode(text,validate=True)
    except (ValueError,TypeError):raise ValueError("CREDENTIAL_ENCODING") from None
    require(base64.b64encode(raw).decode("ascii")==text,"CREDENTIAL_ENCODING")
    secret=native(raw,decrypt=True)
    require(len(secret)==32,"CONTINUATION_KEY_SCOPE")
    return secret

def private_path():
    require(sys.platform=="win32" and os.environ.get("LOCALAPPDATA"),"WINDOWS_DPAPI_REQUIRED")
    folder=Path(os.environ["LOCALAPPDATA"])/"tw-stock-private"
    require(folder.is_absolute(),"CREDENTIAL_PATH")
    for q in (folder,*folder.parents):o.safe_dir(q)
    return folder/NAME

def load(path):
    require(path==private_path() and path.is_file() and not v.p._is_reparse(path),"CREDENTIAL_PATH")
    return recover(o.read(path,65536))

def preflight(root):
    for q in (root,*root.parents):o.safe_dir(q)
    prior=v.c.b.a.pinned(m.safe_file(root/PARENT_NAME,root),PARENT_SHA,1024*1024)
    require(prior["status"]=="V113H9_SCHEDULE_MONITOR_PREFLIGHT_COMPLETE"
        and prior["schedule"]==m.schedule() and prior["schedule_sha256"]==v.a.digest(m.schedule())
        and prior["monitor_read_only"] is True and prior["scheduler_installed"] is False
        and prior["model_release"]=="BLOCKED","PARENT_SCOPE")
    return prior

def probe():
    secret=secrets.token_bytes(32)
    obj=protect(secret);require(recover(obj)==secret,"DPAPI_ROUNDTRIP")
    raw=base64.b64decode(obj["ciphertext_b64"]);bad=bytearray(raw);bad[-1]^=1
    broken={**obj,"ciphertext_b64":base64.b64encode(bad).decode("ascii")}
    try:recover(broken)
    except ValueError:pass
    else:raise ValueError("DPAPI_TAMPER_NOT_REJECTED")
    try:native(raw,decrypt=True,entropy=ENTROPY+b"-wrong")
    except ValueError:pass
    else:raise ValueError("DPAPI_ENTROPY_NOT_REJECTED")
    return {"synthetic_dpapi_roundtrip":True,"ciphertext_tamper_rejected":True,
        "wrong_entropy_rejected":True,"synthetic_credential_persisted":False}

def provision(root,vault):
    path=private_path()
    require(not m.present(path),"CREDENTIAL_EXISTS_REVIEW")
    paths,_,_,_,_,_,_=b.preflight(root)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(vault)
    try:secret=h.seed.secret_from_key(key)
    finally:del key
    try:
        h.x.load_checkpoint(paths["checkpoint"],secret)
        obj=protect(secret)
        require(recover(obj)==secret,"DPAPI_ROUNDTRIP")
        o.write(path,obj)
        require(load(path)==secret,"CREDENTIAL_READBACK")
    finally:del secret
    return {"status":"V113H10_CONTINUATION_CREDENTIAL_PROVISIONED",
        "credential_path":str(path),"checkpoint_authenticated":True,
        "real_vaults_opened":1,"raw_archive_key_persisted":False,
        "scheduler_installed":False,"trade_authorized":False,"model_release":"BLOCKED"}

def run_day(root,day,now):
    # Unattended entry is limited to the due, not missed, unoccupied day.
    h.intake.gate(day,now())
    status=m.progress(root,now())
    require(status["status"]=="DUE_MANUAL_RESEARCH_RUN"
        and status["next_scheduled_date"]==day,"AUTOMATION_REVIEW_REQUIRED")
    paths,_,reg,history,old,models,_=b.preflight(root)
    secret=load(private_path())
    try:
        h.x.load_checkpoint(paths["checkpoint"],secret)
        result,pin=b.run(root,paths,reg,history,old,secret,models,day,now)
    finally:del secret
    return {**result,"report_sha256":pin,"continuation_credential_used":True,
        "real_vaults_opened":0,"scheduler_installed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--output",type=Path)
    group.add_argument("--provision",action="store_true")
    group.add_argument("--run-day")
    p.add_argument("--vault",type=Path)
    z=p.parse_args();root=z.root.absolute()
    require(bool(z.vault)==bool(z.provision),"MODE")
    preflight(root)
    if z.provision or z.run_day:
        try:
            report=provision(root,z.vault) if z.provision else run_day(root,z.run_day,lambda:datetime.now(timezone.utc))
        except Exception:raise SystemExit("Credential or research operation failed; inspect locally, no secrets printed") from None
    else:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not m.present(out),"OUTPUT_SCOPE")
        report={**probe(),"status":"V113H10_WINDOWS_CREDENTIAL_PREFLIGHT_COMPLETE",
            "parent_sha256":PARENT_SHA,"credential_scope":"CURRENT_USER_CONTINUATION_ONLY",
            "master_archive_key_persisted":False,"real_credential_provisioned":False,
            "real_vaults_opened":0,"scheduler_installed":False,"live_scheduler_enabled":False,
            "cloud_credential_portable":False,"profitability_verified":False,
            "prospective_protocol_activated":False,**{k:0 for k in h.d.ZERO},
            "trade_authorized":False,"model_release":"BLOCKED"}
        o.write(out,report)
        print(out)
        report={**report,"report_sha256":f.file_sha(out)}
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":main()
