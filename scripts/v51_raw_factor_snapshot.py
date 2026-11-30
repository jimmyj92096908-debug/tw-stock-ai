"""Encrypted 12-dimensional raw-price research features; no labels or fitting."""
import argparse
from collections import Counter
import gzip
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import struct
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.twse_local_encrypted_archive import _frame,_read_exact,_gunzip_bounded,_key
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import Accumulator,SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED
from src.technical_indicators import compute_indicators
from src.smc_indicators import compute_smc

OUTPUT="v51-raw-factors-20261127.v51fenc"
VERSION="v51-contiguous-raw-stored-volume-12-v1"
FIELDS=("raw_ret5","raw_ret20","raw_ma20_gap","raw_ma55_gap","raw_rsi14_fraction",
        "raw_atr14_fraction","stored_volume_vs_ma20","raw_smc_trend",
        "raw_smc_bos_bullish","raw_smc_bos_bearish","raw_smc_choch_bullish","raw_smc_choch_bearish")
EXPECTED={"twse":823412,"tpex":478704}
MAGIC=b"V51RAWFACTORS-AESGCM-1\n"
CHUNK=1000
MAX_BYTES=400_000_000

def vectors(rows):
    if len(rows)<240:
        return
    tech=compute_indicators(rows)
    smc=compute_smc(rows)
    for i in range(239,len(rows)):
        r,t,s=rows[i],tech[i],smc[i]
        if any(x[k]!=r[k] for x in (t,s) for k in ("market","stock_id","trade_date")):
            raise ValueError("FEATURE_IDENTITY")
        c=r["close"]
        if t["volume_ma20"] is None or t["volume_ma20"]<=0:
            continue
        v=[c/rows[i-5]["close"]-1,c/rows[i-20]["close"]-1,c/t["ma20"]-1,c/t["ma55"]-1,
           t["rsi14"]/100,t["atr14"]/c,r["volume"]/t["volume_ma20"],
           s["trend_direction"],int(s["bos_bullish"]),int(s["bos_bearish"]),
           int(s["choch_bullish"]),int(s["choch_bearish"])]
        if not all(math.isfinite(x) for x in v):
            raise ValueError("FEATURE_FINITE")
        yield [r["market"],r["stock_id"],r["trade_date"],[round(x,12) for x in v]]

class FeatureAccumulator(Accumulator):
    def __init__(self,calendar,emit):
        super().__init__(calendar)
        self.emit=emit
        self.input_rows=Counter()
    def flush(self):
        if self.current:
            self.input_rows[self.current[0]["market"]]+=len(self.current)
            for r in vectors(self.current):
                self.emit(r)
            self.current.clear()

def context(calendar,input_hash,expected):
    return enc({"version":VERSION,"fields":FIELDS,"calendar":hashlib.sha256(enc(calendar)).hexdigest(),
                "input_sha256":input_hash,"expected":expected})

def cipher(key,salt):
    return AESGCM(hmac.digest(_key(key),b"V51 raw factor snapshot v1\x00"+salt,"sha256"))

def validate(row,dates,previous):
    if not isinstance(row,list) or len(row)!=4:
        raise ValueError("VECTOR_SCHEMA")
    m,s,d,v=row
    k=(m,s,d)
    if m not in BASELINE or not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s) or s in EXCLUDED or d not in dates or previous is not None and k<=previous:
        raise ValueError("VECTOR_KEY")
    if not isinstance(v,list) or len(v)!=12 or any(type(x) not in (int,float) or not math.isfinite(x) for x in v):
        raise ValueError("VECTOR_VALUES")
    if any(x< -1 for x in v[:4]) or not 0<=v[4]<=1 or min(v[5:7])<0 or v[7] not in (-1,0,1) or any(x not in (0,1) for x in v[8:]):
        raise ValueError("VECTOR_RANGE")
    return k

class Ledger:
    def __init__(self,calendar,expected):
        self.dates=set(calendar)
        self.last=calendar[-1]
        self.expected=expected
        self.counts=Counter()
        self.latest=Counter()
        self.sha=hashlib.sha256()
        self.prev=None
    def add(self,row):
        self.prev=validate(row,self.dates,self.prev)
        m,s,d,_=row
        self.counts[m]+=1
        if self.counts[m]>self.expected[m]:
            raise ValueError("VECTOR_COUNT")
        if d==self.last:
            self.latest[m]+=1
        line=enc(row)+b"\n"
        self.sha.update(line)
        return line
    def footer(self,n):
        if dict(self.counts)!=self.expected:
            raise ValueError("VECTOR_COUNT")
        return {"rows":dict(self.counts),"latest_rows":dict(self.latest),"chunks":n,"vectors_sha256":self.sha.hexdigest()}

def readback(path,key,calendar,input_hash,expected,*,on_row=None):
    """Callback results are provisional until full footer authentication."""
    path=Path(path)
    if not path.is_file() or _is_reparse(path) or path.stat().st_size>MAX_BYTES:
        raise ValueError("FACTOR_FILE")
    ledger=Ledger(calendar,expected)
    with path.open("rb") as f:
        if _read_exact(f,len(MAGIC))!=MAGIC:
            raise ValueError("FACTOR_MAGIC")
        salt,prefix=_read_exact(f,32),_read_exact(f,8)
        c=cipher(key,salt)
        aad=hashlib.sha256(MAGIC+salt+prefix+context(calendar,input_hash,expected)).digest()
        for n in range(sum(expected.values())//CHUNK+2):
            kind=_read_exact(f,1)
            size=struct.unpack(">I",_read_exact(f,4))[0]
            if kind not in (b"C",b"F") or not 16<=size<=3_000_000:
                raise ValueError("FACTOR_FRAME")
            i=n.to_bytes(4,"big")
            raw=c.decrypt(prefix+i,_read_exact(f,size),aad+kind+i)
            if kind==b"F":
                footer=ledger.footer(n)
                if raw!=enc(footer) or f.read(1):
                    raise ValueError("FACTOR_FOOTER")
                return footer
            lines=_gunzip_bounded(raw).splitlines(keepends=True)
            if not 1<=len(lines)<=CHUNK:
                raise ValueError("FACTOR_CHUNK")
            for line in lines:
                row=json.loads(line)
                if ledger.add(row)!=line:
                    raise ValueError("FACTOR_CANONICAL")
                if on_row is not None:
                    on_row(row)
    raise ValueError("FACTOR_FOOTER_MISSING")

def build(source,dest,key,calendar,input_counts,input_hash,expected):
    dest=Path(dest)
    if not dest.parent.is_dir() or _is_reparse(dest.parent) or any((p/".git").exists() for p in dest.parents):
        raise ValueError("PRIVATE_ROOT")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Existing factor snapshot; verify separately")
    # No final file until full source authentication. Temp file contains only ciphertext.
    temp=dest.with_name(dest.name+".partial-"+secrets.token_hex(8))
    salt,prefix=secrets.token_bytes(32),secrets.token_bytes(8)
    c=cipher(key,salt)
    aad=hashlib.sha256(MAGIC+salt+prefix+context(calendar,input_hash,expected)).digest()
    ledger=Ledger(calendar,expected)
    buf=[]
    n=0
    created=False
    try:
        with temp.open("xb") as f:
            created=True
            f.write(MAGIC+salt+prefix)
            def flush():
                nonlocal n
                if buf:
                    _frame(f,c,aad,prefix,n,b"C",gzip.compress(b"".join(buf),compresslevel=6,mtime=0))
                    buf.clear()
                    n+=1
            def emit(row):
                buf.append(ledger.add(row))
                if len(buf)==CHUNK:
                    flush()
            acc=FeatureAccumulator(calendar,emit)
            footer=verify(source,key,calendar,input_counts,on_row=acc.consume)
            if footer["rows_sha256"]!=input_hash:
                raise ValueError("INPUT_DIGEST")
            acc.flush()
            if dict(acc.input_rows)!=input_counts:
                raise ValueError("INPUT_COUNT")
            flush()
            result=ledger.footer(n)
            _frame(f,c,aad,prefix,n,b"F",enc(result))
            f.flush()
            os.fsync(f.fileno())
        if readback(temp,key,calendar,input_hash,expected)!=result:
            raise ValueError("FACTOR_READBACK")
        # Hard link publishes the already verified file exclusively, without overwrite.
        os.link(temp,dest)
        return result
    finally:
        if created:
            temp.unlink(missing_ok=True)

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
        dest=a.root/OUTPUT
        result=(readback(dest,key,calendar,SNAPSHOT_HASH,EXPECTED) if dest.exists()
                else build(a.root/NAME,dest,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED))
        print(json.dumps({"status":"ENCRYPTED_RAW_FACTOR_READBACK_PASS","version":VERSION,"fields":FIELDS,
            "file":OUTPUT,"bytes":dest.stat().st_size,**result,"input_sha256":SNAPSHOT_HASH,
            "reference_sha256":EXPECTED_HASH,"warmup_sessions":240,"stored_volume_basis_verified":False,
            "corporate_actions_verified":False,"historical_listing_verified":False,"point_in_time_verified":False,
            "compatible_with_formal_21_factor_schema":False,"approved_training_rows":0,"model_release":"BLOCKED",
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0},indent=2,allow_nan=False))
    finally:
        del key
