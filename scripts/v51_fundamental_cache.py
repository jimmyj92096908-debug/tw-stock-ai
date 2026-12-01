"""Immutable local cache of first-observed SQL rows, independently replayed on load."""
from datetime import date,datetime
from decimal import Decimal
import hashlib
import hmac
from pathlib import Path
from scripts.v51_dashboard_fundamentals import SCHEMAS,cutoff,assemble,numeric
from scripts.v51_next_lagged_chip import seal,open_state
from scripts.v51_daily_bundle import file_meta
from scripts.v51_continuation_seed import check_new_path

LIMIT=6*1024*1024
BASE=("market","stock_id","period_end","first_observed_at","payload_sha256","latest")
FLAGS={"eps_outlier_suppressed","accounting_identity_verified"}

def path_for(root,signal):
    cutoff(signal)
    return Path(root)/("v51-fundamentals-"+signal+".v51seed")

def key(secret):
    return hmac.digest(secret,b"V51 fundamental cache key v1","sha256")

def roster(details):
    if not 1<=len(details)<=2500:
        raise ValueError("FUND_CACHE_COHORT")
    return [[s,details[s]["market"]] for s in sorted(details)]

def encode(rows):
    if set(rows)!=set(SCHEMAS):
        raise ValueError("FUND_CACHE_SCHEMA")
    result={}
    for k,seq in rows.items():
        cols=SCHEMAS[k][1].split(",")
        if len(seq)>4000:
            raise ValueError("FUND_CACHE_LIMIT")
        out=[]
        for r in seq:
            if set(r)!=set(BASE)|set(cols) or type(r["latest"]) is not int or r["latest"]!=1:
                raise ValueError("FUND_CACHE_ROW")
            x={f:r[f] for f in ("market","stock_id")}
            x.update(period_end=r["period_end"].isoformat(),first_observed_at=r["first_observed_at"].isoformat(),
                     payload_sha256=str(r["payload_sha256"]).strip(),latest=1)
            for f in cols:
                v=r[f]
                if f in FLAGS:
                    if type(v) is not bool:
                        raise ValueError("FUND_CACHE_FLAG")
                    x[f]=v
                else:
                    v=numeric(v)
                    x[f]=None if v is None else str(v)
            out.append(x)
        result[k]=out
    return result

def decode(rows):
    if set(rows)!=set(SCHEMAS):
        raise ValueError("FUND_CACHE_SCHEMA")
    result={}
    for k,seq in rows.items():
        cols=SCHEMAS[k][1].split(",")
        if not isinstance(seq,list) or len(seq)>4000:
            raise ValueError("FUND_CACHE_LIMIT")
        out=[]
        for r in seq:
            if set(r)!=set(BASE)|set(cols) or type(r["latest"]) is not int or r["latest"]!=1:
                raise ValueError("FUND_CACHE_ROW")
            x=dict(r)
            x["period_end"]=date.fromisoformat(r["period_end"])
            x["first_observed_at"]=datetime.fromisoformat(r["first_observed_at"])
            for f in cols:
                v=r[f]
                if f in FLAGS:
                    if type(v) is not bool:
                        raise ValueError("FUND_CACHE_FLAG")
                elif v is not None:
                    if not isinstance(v,str) or len(v)>100:
                        raise ValueError("FUND_CACHE_NUMERIC")
                    x[f]=numeric(Decimal(v))
            out.append(x)
        result[k]=out
    if encode(result)!=rows:
        raise ValueError("FUND_CACHE_CANONICAL")
    return result

def load(root,secret,details,signal):
    p=path_for(root,signal)
    before=file_meta(Path(root),p,LIMIT)
    with p.open("rb") as f:
        raw=f.read(LIMIT+1)
    if len(raw)>LIMIT or hashlib.sha256(raw).hexdigest()!=before["sha256"]:
        raise ValueError("FUND_CACHE_DRIFT")
    obj=open_state(raw,key(secret))
    if (set(obj)!={"schema","signal","cutoff","roster","rows"} or obj["schema"]!="V51_FUNDAMENTAL_CACHE_V1"
        or obj["signal"]!=signal or obj["cutoff"]!=cutoff(signal).isoformat() or obj["roster"]!=roster(details)):
        raise ValueError("FUND_CACHE_BINDING")
    result=assemble(details,signal,decode(obj["rows"]))
    if file_meta(Path(root),p,LIMIT)!=before:
        raise ValueError("FUND_CACHE_DRIFT")
    return result

def save(root,secret,details,signal,rows):
    p=path_for(root,signal)
    check_new_path(p)
    observed=assemble(details,signal,rows)
    encoded=encode(rows)
    if assemble(details,signal,decode(encoded))!=observed:
        raise ValueError("FUND_CACHE_PARITY")
    obj={"schema":"V51_FUNDAMENTAL_CACHE_V1","signal":signal,"cutoff":cutoff(signal).isoformat(),
         "roster":roster(details),"rows":encoded}
    from scripts.v51_next_lagged_chip import enc
    if len(enc(obj))>LIMIT-100:
        raise ValueError("FUND_CACHE_LIMIT")
    seal(p,key(secret),obj)
    actual=load(root,secret,details,signal)
    if actual!=observed:
        raise ValueError("FUND_CACHE_PARITY")
    return actual
