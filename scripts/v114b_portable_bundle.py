"""V114B: private allowlisted ZIP transport, exact verification, no network.

The archive is not encrypted as a whole. It contains private research inputs
and already-encrypted continuation checkpoints, never archive keys or passwords.
Transfer only through an owner-controlled authenticated SSH connection.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import zipfile
from scripts import v114a_portable_inputs as a

m=a.m;o=a.o;f=a.f;require=a.require
MANIFEST_NAME="v114a-portable-inputs-20261205-175258-606.json"
MANIFEST_SHA="b8775512e87eb0754ba09139a34db4b858fd72139d31f46c8990ca7f9648e546"
FILES_SHA="e6b91bfe5fb108833cb943640d7e6f5b39447238ea5f91a24cb325304ccf6309"
TOTAL=51326024
MAX_ZIP=64*1024*1024
MAX_MANIFEST=1024*1024
CHUNK=1024*1024

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def parse_manifest(raw):
    require(0<len(raw)<=MAX_MANIFEST and sha(raw)==MANIFEST_SHA,"MANIFEST_PIN")
    p=json.loads(raw.decode("utf-8"))
    rows=p["files"]
    require(p["kind"]==a.KIND and p["file_count"]==len(rows)==len(a.names())
        and [r["relative_path"] for r in rows]==a.names()
        and p["total_bytes"]==TOTAL and p["files_sha256"]==FILES_SHA
        and a.v.a.digest(rows)==FILES_SHA,"MANIFEST_SCOPE")
    require(all(set(r)=={"relative_path","bytes","sha256"}
        and type(r["bytes"]) is int and 0<r["bytes"]<=MAX_ZIP
        and isinstance(r["sha256"],str) and re.fullmatch("[0-9a-f]{64}",r["sha256"])
        for r in rows) and sum(r["bytes"] for r in rows)==TOTAL,"MANIFEST_ROWS")
    require(p["credentials_included"] is False and p["master_archive_included"] is False
        and p["trade_authorized"] is False and p["scheduler_activation_authorized"] is False
        and p["model_release"]=="BLOCKED","MANIFEST_SAFETY")
    return p

def parents(path):
    for q in path.parents:o.safe_dir(q)

def exclusive(path):
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
    return os.fdopen(os.open(path,flags,0o600),"wb")

def copy_checked(src,dst,size,pin):
    h=hashlib.sha256();n=0
    while True:
        raw=src.read(CHUNK)
        if not raw:break
        n+=len(raw)
        require(n<=size,"MEMBER_SIZE")
        h.update(raw)
        if dst is not None:dst.write(raw)
    require(n==size and h.hexdigest()==pin,"MEMBER_PIN")

def info(name):
    z=zipfile.ZipInfo(name)
    z.create_system=3
    z.external_attr=(stat.S_IFREG|0o600)<<16
    z.compress_type=zipfile.ZIP_STORED
    return z

def check_members(z):
    items=z.infolist()
    require(len(items)==len(a.names())+1 and
        [i.filename for i in items]==[MANIFEST_NAME,*a.names()],"ARCHIVE_MEMBERS")
    require(not z.comment and all(
        i.orig_filename==i.filename and not i.is_dir()
        and i.compress_type==zipfile.ZIP_STORED
        and not i.flag_bits&1 and i.compress_size==i.file_size
        and stat.S_ISREG(i.external_attr>>16)
        and 0<i.file_size<=MAX_ZIP for i in items),"ARCHIVE_MEMBER_SCOPE")
    require(items[0].file_size<=MAX_MANIFEST,"MANIFEST_SIZE")
    raw=z.read(items[0]);p=parse_manifest(raw)
    for i,r in zip(items[1:],p["files"],strict=True):
        require(i.file_size==r["bytes"],"MEMBER_SIZE")
        with z.open(i) as src:copy_checked(src,None,r["bytes"],r["sha256"])
    return raw,p

def inspect(archive,pin=None):
    parents(archive)
    require(archive.is_file() and not a.v.p._is_reparse(archive)
        and 0<archive.stat().st_size<=MAX_ZIP,"ARCHIVE_SCOPE")
    before=f.file_sha(archive)
    if pin is not None:require(before==pin,"ARCHIVE_PIN")
    with zipfile.ZipFile(archive,"r") as z:raw,p=check_members(z)
    require(f.file_sha(archive)==before,"ARCHIVE_CHANGED")
    return raw,p,before

def pack(root,archive):
    for q in (root,*root.parents):o.safe_dir(q)
    require(archive.parent==root and archive.suffix==".zip" and not m.present(archive),"OUTPUT_SCOPE")
    src=m.safe_file(root/MANIFEST_NAME,root)
    require(src.stat().st_size<=MAX_MANIFEST,"MANIFEST_SIZE")
    raw=src.read_bytes();p=parse_manifest(raw)
    a.source_gate(root)
    a.verify(root,p)
    with exclusive(archive) as stream,zipfile.ZipFile(stream,"w",allowZip64=False) as z:
        z.writestr(info(MANIFEST_NAME),raw)
        for row in p["files"]:
            path=m.safe_file(root/row["relative_path"],root)
            with path.open("rb") as inp,z.open(info(row["relative_path"]),"w") as out:
                copy_checked(inp,out,row["bytes"],row["sha256"])
    _,_,pin=inspect(archive)
    require(f.file_sha(src)==MANIFEST_SHA,"MANIFEST_CHANGED")
    return p,pin

def unpack(archive,pin,dest):
    # Verify all archive contents before creating any destination.
    raw,p,verified=inspect(archive,pin)
    parents(dest)
    require(not m.present(dest),"DESTINATION_EXISTS")
    dest.mkdir(mode=0o700,exist_ok=False)
    with zipfile.ZipFile(archive,"r") as z:
        again,q=check_members(z)
        require(again==raw and q==p,"ARCHIVE_CHANGED")
        for row in p["files"]:
            path=dest/row["relative_path"]
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            parents(path)
            with z.open(row["relative_path"]) as src,exclusive(path) as out:
                copy_checked(src,out,row["bytes"],row["sha256"])
        with exclusive(dest/MANIFEST_NAME) as out:out.write(raw)
    require(f.file_sha(archive)==verified,"ARCHIVE_CHANGED")
    # Full destination replay is mandatory: no cross-platform tolerance waiver.
    a.verify(dest,p)
    require(f.file_sha(dest/MANIFEST_NAME)==MANIFEST_SHA,"MANIFEST_CHANGED")
    return p,verified

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("pack","inspect","unpack"))
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--root",type=Path)
    p.add_argument("--archive-sha256")
    z=p.parse_args();archive=z.archive.absolute()
    if z.action=="pack":
        require(z.root is not None and z.archive_sha256 is None,"MODE")
        manifest,pin=pack(z.root.absolute(),archive)
    else:
        require(z.archive_sha256 is not None and re.fullmatch("[0-9a-f]{64}",z.archive_sha256),"ARCHIVE_PIN_REQUIRED")
        if z.action=="inspect":
            require(z.root is None,"MODE")
            _,manifest,pin=inspect(archive,z.archive_sha256)
        else:
            require(z.root is not None,"MODE")
            manifest,pin=unpack(archive,z.archive_sha256,z.root.absolute())
    print(json.dumps({"status":"V114B_"+z.action.upper()+"_COMPLETE",
        "archive":str(archive),"archive_sha256":pin,"archive_bytes":archive.stat().st_size,
        "manifest_sha256":MANIFEST_SHA,"files_sha256":FILES_SHA,
        "research_input_files":manifest["file_count"],"archive_members":manifest["file_count"]+1,
        "research_input_bytes":TOTAL,"credentials_included":False,
        "master_archive_included":False,"whole_archive_encrypted":False,
        "destination_model_exact_replay":z.action=="unpack",
        "network_requested":False,"real_vaults_opened":0,
        "scheduler_enabled":False,"production_neon_writes":0,"line_messages_sent":0,
        "orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"},indent=2))

if __name__=="__main__":main()
