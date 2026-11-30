"""Encrypted local OHLCV research snapshot; no plaintext export or release approval."""
import argparse
from collections import Counter
from datetime import date
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import struct
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.twse_local_encrypted_archive import _frame,_read_exact,_gunzip_bounded,_key
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED
from scripts.v51_gap_queue import BASELINE,digest,load
from scripts.v51_issuer_depth import EXPECTED_HASH,EXPECTED_DAYS,load_frozen_calendar

NAME="v51-research-20261127.v51enc"
MAGIC=b"V51RESEARCH-AESGCM-1\n"
QUEUE_HASH="1da00211cb6f9af4f59f86ad4ca978d2a68b56d7da805384b6e338361c4f00c2"
MAX_BYTES=300_000_000
CHUNK=1000

def enc(obj):
    return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def cipher_for(key,salt):
    return AESGCM(hmac.digest(_key(key),b"V51 research snapshot v1\x00"+salt,"sha256"))

def checked(row,dates,previous):
    if not isinstance(row,(list,tuple)) or len(row)!=4:
        raise ValueError("SNAPSHOT_ROW")
    m,s,d,signature=row
    k=(m,s,d)
    if (m not in BASELINE or not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s)
        or s in EXCLUDED or d not in dates or previous is not None and k<=previous):
        raise ValueError("SNAPSHOT_KEY")
    if not isinstance(signature,str) or not re.fullmatch(r"[0-9]{1,16}(?:,[0-9]{1,16}){4}",signature):
        raise ValueError("SNAPSHOT_VALUE")
    o,h,l,c,v=map(int,signature.split(","))
    if not 0<l<=min(o,c)<=max(o,c)<=h<=10**12 or not 0<=v<=2**53-1:
        raise ValueError("SNAPSHOT_OHLCV")
    if signature!=",".join(map(str,(o,h,l,c,v))):
        raise ValueError("SNAPSHOT_NONCANONICAL")
    return k

def verify(path,key,calendar,expected,*,on_row=None):
    """Callback is provisional until the authenticated footer passes; no external effects."""

    path=Path(path)
    if not path.is_file() or _is_reparse(path) or path.stat().st_size>MAX_BYTES:
        raise ValueError("SNAPSHOT_FILE")
    dates=set(calendar)
    counts=Counter()
    h=hashlib.sha256()
    previous=None
    n=0
    with path.open("rb") as f:
        if _read_exact(f,len(MAGIC))!=MAGIC:
            raise ValueError("SNAPSHOT_MAGIC")
        salt=_read_exact(f,32)
        prefix=_read_exact(f,8)
        cipher=cipher_for(key,salt)
        aad=hashlib.sha256(MAGIC+salt+prefix+enc({"calendar":digest(calendar),"expected":expected})).digest()
        while n<=sum(expected.values())//CHUNK+1:
            kind=_read_exact(f,1)
            size=struct.unpack(">I",_read_exact(f,4))[0]
            if kind not in (b"C",b"F") or not 16<=size<=3_000_000:
                raise ValueError("SNAPSHOT_FRAME")
            i=n.to_bytes(4,"big")
            raw=cipher.decrypt(prefix+i,_read_exact(f,size),aad+kind+i)
            if kind==b"F":
                footer={"rows":dict(counts),"chunks":n,"rows_sha256":h.hexdigest()}
                if json.loads(raw)!=footer or dict(counts)!=expected or f.read(1):
                    raise ValueError("SNAPSHOT_FOOTER")
                return footer
            plain=_gunzip_bounded(raw)
            lines=plain.splitlines(keepends=True)
            if not 1<=len(lines)<=CHUNK or not plain.endswith(b"\n"):
                raise ValueError("SNAPSHOT_CHUNK")
            for line in lines:
                row=json.loads(line)
                if line!=enc(row)+b"\n":
                    raise ValueError("SNAPSHOT_CANONICAL")
                previous=checked(row,dates,previous)
                counts[row[0]]+=1
                if counts[row[0]]>expected[row[0]]:
                    raise ValueError("SNAPSHOT_COUNT")
                h.update(line)
                if on_row is not None:
                    on_row(row)
            n+=1
    raise ValueError("SNAPSHOT_MISSING_FOOTER")

def write_snapshot(path,key,rows,calendar,expected):
    path=Path(path)
    if not path.parent.is_dir() or _is_reparse(path.parent) or any((p/".git").exists() for p in path.parents):
        raise ValueError("SNAPSHOT_PRIVATE_DIRECTORY")
    dates=set(calendar)
    salt=secrets.token_bytes(32)
    prefix=secrets.token_bytes(8)
    cipher=cipher_for(key,salt)
    aad=hashlib.sha256(MAGIC+salt+prefix+enc({"calendar":digest(calendar),"expected":expected})).digest()
    counts=Counter()
    h=hashlib.sha256()
    previous=None
    n=0
    buf=[]
    created=False
    try:
        with path.open("xb") as f:
            created=True
            f.write(MAGIC+salt+prefix)
            def flush():
                nonlocal n
                if buf:
                    _frame(f,cipher,aad,prefix,n,b"C",gzip.compress(b"".join(buf),compresslevel=6,mtime=0))
                    n+=1
                    buf.clear()
            for row in rows:
                previous=checked(row,dates,previous)
                counts[row[0]]+=1
                if counts[row[0]]>expected[row[0]]:
                    raise ValueError("SNAPSHOT_COUNT")
                line=enc(row)+b"\n"
                h.update(line)
                buf.append(line)
                if len(buf)==CHUNK:
                    flush()
            flush()
            if dict(counts)!=expected:
                raise ValueError("SNAPSHOT_COUNT")
            footer={"rows":dict(counts),"chunks":n,"rows_sha256":h.hexdigest()}
            _frame(f,cipher,aad,prefix,n,b"F",enc(footer))
            f.flush()
            os.fsync(f.fileno())
        if verify(path,key,calendar,expected)!=footer:
            raise ValueError("SNAPSHOT_READBACK")
        return footer
    except BaseException:
        if created:
            path.unlink(missing_ok=True)
        raise

def save(root,key,rows,calendar,gaps):
    root=Path(root)
    if len(calendar)!=EXPECTED_DAYS or digest(calendar)!=EXPECTED_HASH:
        raise ValueError("SNAPSHOT_CALENDAR")
    queue=load(root)
    if queue["keys_sha256"]!=QUEUE_HASH or queue["keys"]!=sorted([m,s,d] for (m,d),codes in gaps.items() for s in codes):
        raise ValueError("SNAPSHOT_QUEUE_MISMATCH")
    p=root/NAME
    footer=write_snapshot(p,key,rows,calendar,BASELINE)
    return {"status":"ENCRYPTED_SNAPSHOT_READBACK_PASS","file":NAME,"bytes":p.stat().st_size,
            **footer,"reference_sha256":EXPECTED_HASH,"queue_sha256":QUEUE_HASH,
            "raw_price_precision_scale":10000,"fields":["market","stock_id","date","scaled_OHLC_and_volume"],
            "source_metadata_not_in_snapshot":True,"historical_listing_verified":False,
            "corporate_actions_verified":False,"approved_training_rows":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        footer=verify(a.root/NAME,key,calendar,BASELINE)
        print(json.dumps({"status":"ENCRYPTED_SNAPSHOT_READBACK_PASS",**footer,"approved_training_rows":0,"model_release":"BLOCKED"},indent=2))
    finally:
        del key
