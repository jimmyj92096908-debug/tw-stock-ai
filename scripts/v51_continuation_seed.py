"""Owner-pinned offline replay and encrypted continuation seed (research only)."""
import gzip
import hashlib
import hmac
import json
import math
import os
from collections import Counter
from fractions import Fraction
from pathlib import Path
import re
import secrets
import struct
import zlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.v51_research_snapshot import enc
from scripts.twse_local_encrypted_archive import _key,_frame,_read_exact
from scripts.v51_next_session_technical import Extension,extended_bar,scaled_prices,vectors
from scripts.v51_full_scope_technical import DATES,MARKETS,SIGNAL,CHIP_DAY,SECOND,read_bounded,_is_reparse,LIMIT,digest
from scripts.v51_tpex_daily_quotes_bridge import pinned_candidate,params,CANDIDATE,JSON_LIMIT

TECH_PIN="fab02ed450ee6606b4d8d1e1669d8ee8aec05fe29d5337d8a55ad89e4d7d7b5a"
JOIN_PIN="4eb9baf12063420940f9271c291f0e3d1050ef4860796f90230f99390708ae70"
SCORE_PIN="c3e9b835bcff57687bbdb75418060ea4f7de6062b344e799ad7a650072e06be6"
MANIFEST_PIN="d918608c43303d9fba7eb9b165eb101474ce036ea19bd086e22a45149997beff"
NEW_PINS={
    "2026-11-27":("687c895e0f4a35539c31e644654a35887aaf5d969ec9359154d9d37dff65f29e",1995296,"2026-12-01T05:02:50.616663+00:00",862),
    "2026-11-30":("b9ff478904d7b0ef919555e18012e57b898b40350c25a5f7cf8fc7cabf292747",2006075,"2026-12-01T05:03:11.675209+00:00",876)}
MAGIC=b"V51CONTINUATION-AESGCM-1\n"
MAX_RECORD=1_000_000
MAX_FILE=150_000_000
MAX_ISSUERS=2000
BAR_FIELDS=("trade_date","open","high","low","close","volume")

def verify_report(path):
    r=json.loads(read_bounded(path,LIMIT))
    expected={"status":"HISTORICAL_NEXT_SESSION_DUAL_MODEL_REPLAY_COMPLETE",
              "signal_date":SIGNAL,"technical_extension_rows":1486,
              "technical_extension_by_market":{"twse":903,"tpex":583},
              "technical_extension_sha256":TECH_PIN,"historical_joined_rows":1432,
              "historical_joined_by_market":{"twse":901,"tpex":531},
              "historical_joined_feature_sha256":JOIN_PIN,"historical_model_score_rows":2864,
              "historical_scores_sha256":SCORE_PIN,"manifest_sha256":MANIFEST_PIN,
              "historical_pooled_scoring_gate_passed":True,"historical_pooled_scores_recomputed":True,
              "original_feature_pins_verified":True,"prior_twse_join_pin_verified":True,
              "normalized_chip_pin_verified":True,"new_predictions_issued":0,"model_fit_runs":0,
              "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    if any(r.get(k)!=v for k,v in expected.items()):
        raise ValueError("CONTINUATION_PRIOR_DRIFT")
    if r.get("tpex_full_scope_comparison_by_date")!={d:{"FULL_EXACT_SHARES":588} for d in (SECOND,CHIP_DAY)}:
        raise ValueError("CONTINUATION_VOLUME_DRIFT")
    rows=r["full_scope_receipts"]
    if len(rows)!=3 or [v["date"] for v in rows]!=list(DATES):
        raise ValueError("CONTINUATION_RECEIPT_ROSTER")
    return r

def saved_candidate(d,report,scope):
    r=verify_report(report)
    rows={v["date"]:v for v in r["full_scope_receipts"]}
    if d==SECOND:
        raw,rec=pinned_candidate(scope)
        if rows[d]!={**rec,"status":"PARSED_DATED_SCOPE_CANDIDATE","rows":880}:
            raise ValueError("CONTINUATION_SECOND_PIN")
        return raw,rec
    sha,size,stamp,n=NEW_PINS[d]
    rec={"date":d,"source":CANDIDATE,"params":params(d),"http_status":200,
         "size":size,"raw_sha256":sha,"captured_at_utc":stamp}
    if rows[d]!={**rec,"status":"PARSED_DATED_SCOPE_CANDIDATE","rows":n}:
        raise ValueError("CONTINUATION_SOURCE_PIN")
    folder=report.with_suffix("")
    rp=folder/("tpex-full-"+d+".receipt.json")
    bp=folder/("tpex-full-"+d+".response.json")
    if any(_is_reparse(p) for p in (report,folder,rp,bp)):
        raise ValueError("CONTINUATION_REPARSE")
    if json.loads(read_bounded(rp,16384))!=rec:
        raise ValueError("CONTINUATION_RECEIPT")
    raw=read_bounded(bp,JSON_LIMIT)
    if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("CONTINUATION_BYTES")
    return raw,{**rec,"reused_saved_bytes":True}

def secret_from_key(key):
    return hmac.digest(_key(key),b"V51 continuation seed root v1","sha256")

def compact(m,s,scale,adjusted,raw20,last):
    return {"market":m,"stock_id":s,"scale":[str(scale.numerator),str(scale.denominator)],
            "adjusted":[[r[f] for f in BAR_FIELDS] for r in adjusted],
            "raw20":raw20,"technical":last[3]}

def unpack(record,calendar,*,expected_signal=SIGNAL):
    if set(record)!={"market","stock_id","scale","adjusted","raw20","technical"}:
        raise ValueError("SEED_SCHEMA")
    m,s=record["market"],record["stock_id"]
    if m not in MARKETS or not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s) or s in ("1589","1808"):
        raise ValueError("SEED_IDENTITY")
    q=record["scale"]
    if not isinstance(q,list) or len(q)!=2 or any(not isinstance(v,str) or not re.fullmatch(r"[1-9][0-9]{0,1000}",v) for v in q):
        raise ValueError("SEED_SCALE")
    scale=Fraction(int(q[0]),int(q[1]))
    if [str(scale.numerator),str(scale.denominator)]!=q:
        raise ValueError("SEED_SCALE_CANONICAL")
    a=record["adjusted"]
    if not isinstance(a,list) or not 240<=len(a)<=len(calendar) or any(not isinstance(r,list) or len(r)!=6 for r in a):
        raise ValueError("SEED_HISTORY_LENGTH")
    if [r[0] for r in a]!=calendar[-len(a):] or calendar[-1]!=expected_signal:
        raise ValueError("SEED_CONTIGUITY")
    for d,o,h,l,c,v in a:
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in (o,h,l,c)) or not 0<l<=min(o,c)<=max(o,c)<=h:
            raise ValueError("SEED_OHLC")
        if type(v) is not int or not 0<=v<=2**53-1:
            raise ValueError("SEED_VOLUME")
    raw=record["raw20"]
    if not isinstance(raw,list) or len(raw)!=20:
        raise ValueError("SEED_RAW20")
    for row,b in zip(raw,a[-20:]):
        if not isinstance(row,list) or len(row)!=4 or row[0]!=b[0] or any(type(x) is not int for x in row[1:]) or min(row[1:3])<=0 or row[3]!=b[5]:
            raise ValueError("SEED_RAW20_IDENTITY")
    t=record["technical"]
    if not isinstance(t,list) or len(t)!=12 or any(type(x) not in (float,int) or not math.isfinite(x) for x in t):
        raise ValueError("SEED_TECHNICAL")
    return [{"market":m,"stock_id":s,**dict(zip(BAR_FIELDS,r))} for r in a]

def unzip_record(raw):
    d=zlib.decompressobj(16+zlib.MAX_WBITS)
    out=d.decompress(raw,MAX_RECORD+1)
    if not d.eof or d.unused_data or d.unconsumed_tail or len(out)>MAX_RECORD:
        raise ValueError("SEED_COMPRESSED_BOUND")
    obj=json.loads(out)
    if enc(obj)!=out:
        raise ValueError("SEED_CANONICAL")
    return obj

class SeedExtension(Extension):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.seeds=[]
        self.seed_bytes=0
    def flush(self):
        candidate=None
        before=len(self.latest)
        if self.raw and self.raw[-1]["trade_date"]==CHIP_DAY:
            k=(self.raw[-1]["market"],self.raw[-1]["stock_id"])
            if k in self.prices and k not in self.affected and k in self.ratios and len(self.adjusted)>=239:
                try:
                    b=self.prices[k]
                    new=extended_bar(b,self.ratios[k],self.scale)
                    o,_,_,c=scaled_prices(b)
                    raw20=[[r["trade_date"],round(r["open"]*10000),round(r["close"]*10000),r["volume"]] for r in self.raw[-19:]]
                    raw20.append([SIGNAL,o,c,new["volume"]])
                    candidate=(k,self.scale,self.adjusted+[new],raw20)
                except ValueError:
                    candidate=None
        super().flush()
        if len(self.latest)!=before:
            if len(self.latest)!=before+1 or candidate is None:
                raise ValueError("SEED_EXTENSION_PARITY")
            (m,s),scale,bars,raw20=candidate
            item=compact(m,s,scale,bars,raw20,self.latest[-1])
            unpack(item,self.calendar+[SIGNAL])
            plain=enc(item)
            if len(plain)>MAX_RECORD or len(self.seeds)>=MAX_ISSUERS:
                raise ValueError("SEED_RECORD_LIMIT")
            packed=gzip.compress(plain,compresslevel=6,mtime=0)
            self.seed_bytes+=len(packed)
            if self.seed_bytes>MAX_FILE:
                raise ValueError("SEED_SIZE")
            self.seeds.append(packed)

def replay_last(record,calendar,*,expected_signal=SIGNAL):
    rows=unpack(record,calendar,expected_signal=expected_signal)
    last=None
    for last in vectors(rows):
        pass
    expected=[record["market"],record["stock_id"],expected_signal,record["technical"]]
    if last!=expected:
        raise ValueError("SEED_VECTOR_PARITY")
    return last

def proof_for(report):
    expected={"technical_extension_sha256":TECH_PIN,"historical_joined_feature_sha256":JOIN_PIN,
              "historical_scores_sha256":SCORE_PIN,"manifest_sha256":MANIFEST_PIN,
              "technical_extension_rows":1486,"historical_joined_rows":1432,"historical_model_score_rows":2864}
    if any(report.get(k)!=v for k,v in expected.items()) or report.get("status")!="HISTORICAL_NEXT_SESSION_DUAL_MODEL_REPLAY_COMPLETE":
        raise ValueError("SEED_REPLAY_DRIFT")
    return expected

def crypto(secret,salt,prefix,calendar,proof):
    cipher=AESGCM(hmac.digest(secret,b"V51 seed file v1"+salt,"sha256"))
    aad=hashlib.sha256(MAGIC+salt+prefix+enc({"calendar":calendar,"proof":proof})).digest()
    return cipher,aad

def readback(path,secret,calendar,proof,*,on_record=None,expected_signal=SIGNAL):
    if not calendar or calendar[-1]!=expected_signal or proof.get("signal_date",SIGNAL)!=expected_signal:
        raise ValueError("SEED_PROOF_DATE")
    path=Path(path)
    if _is_reparse(path) or path.stat().st_size>MAX_FILE:
        raise ValueError("SEED_FILE")
    h=hashlib.sha256()
    counts=Counter()
    tech=[]
    previous=None
    with path.open("rb") as f:
        if _read_exact(f,len(MAGIC))!=MAGIC:
            raise ValueError("SEED_MAGIC")
        salt,prefix=_read_exact(f,32),_read_exact(f,8)
        cipher,aad=crypto(secret,salt,prefix,calendar,proof)
        for i in range(MAX_ISSUERS+1):
            kind=_read_exact(f,1)
            size=struct.unpack(">I",_read_exact(f,4))[0]
            if kind not in (b"C",b"F") or not 16<=size<=MAX_RECORD+16:
                raise ValueError("SEED_FRAME")
            n=i.to_bytes(4,"big")
            raw=cipher.decrypt(prefix+n,_read_exact(f,size),aad+kind+n)
            if kind==b"F":
                result={"issuer_counts":dict(counts),"records":i,"seed_records_sha256":h.hexdigest(),
                        "technical_sha256":digest(tech),"proof":proof}
                if raw!=enc(result) or f.read(1) or i!=proof["technical_extension_rows"] or result["technical_sha256"]!=proof["technical_extension_sha256"]:
                    raise ValueError("SEED_FOOTER")
                return result
            obj=unzip_record(raw)
            row=replay_last(obj,calendar,expected_signal=expected_signal)
            k=tuple(row[:2])
            if previous is not None and k<=previous:
                raise ValueError("SEED_ORDER")
            previous=k
            counts[k[0]]+=1
            tech.append(row)
            h.update(enc(obj)+b"\n")
            if on_record is not None:
                on_record(obj) # provisional until footer authenticates; no external effects
    raise ValueError("SEED_FOOTER_MISSING")

def check_new_path(path):
    # lstat on a NEW destination is expected to raise FileNotFoundError.
    # Do not use exists() alone: a dangling symlink also returns False.
    path=Path(os.path.abspath(path))
    if path.suffix!=".v51seed" or not path.parent.is_dir():
        raise ValueError("SEED_OUTPUT_PATH")
    for parent in path.parents:
        if _is_reparse(parent) or os.path.lexists(parent/".git"):
            raise ValueError("SEED_OUTPUT_PATH")
    try:
        path.lstat()
    except FileNotFoundError:
        return path
    raise ValueError("SEED_OUTPUT_PATH")

def publish(path,secret,calendar,packed,proof,*,expected_signal=SIGNAL):
    if not calendar or calendar[-1]!=expected_signal or proof.get("signal_date",SIGNAL)!=expected_signal:
        raise ValueError("SEED_PROOF_DATE")
    path=check_new_path(path)
    temp=path.with_name(path.name+".partial-"+secrets.token_hex(8))
    salt,prefix=secrets.token_bytes(32),secrets.token_bytes(8)
    cipher,aad=crypto(secret,salt,prefix,calendar,proof)
    h=hashlib.sha256()
    counts=Counter()
    tech=[]
    created=False
    try:
        with temp.open("xb") as f:
            created=True
            f.write(MAGIC+salt+prefix)
            for i,p in enumerate(packed):
                if i>=MAX_ISSUERS:
                    raise ValueError("SEED_ISSUER_LIMIT")
                obj=unzip_record(p)
                counts[obj["market"]]+=1
                tech.append([obj["market"],obj["stock_id"],expected_signal,obj["technical"]])
                h.update(enc(obj)+b"\n")
                _frame(f,cipher,aad,prefix,i,b"C",p)
                if f.tell()>MAX_FILE:
                    raise ValueError("SEED_FILE_LIMIT")
            result={"issuer_counts":dict(counts),"records":len(packed),"seed_records_sha256":h.hexdigest(),
                    "technical_sha256":digest(tech),"proof":proof}
            _frame(f,cipher,aad,prefix,len(packed),b"F",enc(result))
            f.flush()
            os.fsync(f.fileno())
        if readback(temp,secret,calendar,proof,expected_signal=expected_signal)!=result:
            raise ValueError("SEED_READBACK")
        check_new_path(path)
        os.link(temp,path)
        return result
    finally:
        if created:
            temp.unlink(missing_ok=True)
