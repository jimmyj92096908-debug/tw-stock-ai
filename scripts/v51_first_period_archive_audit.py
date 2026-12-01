"""Read-only verification of the pinned Nov 30 legacy research archive."""
import argparse
import base64
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from scripts.v51_research_snapshot import enc
from scripts.v51_mops_multiyear import read_bounded

SIGNAL="2026-11-30"
ENTRY="2026-12-01"
TZ=timezone(timedelta(hours=8))
START=datetime(2026,11,30,15,0,tzinfo=TZ)
END=datetime(2026,12,1,9,0,tzinfo=TZ)
PIN="ef96004c83a3bd2e554fef06c975f73862d5a297cefb4e4391cd5facfdc8e3b4"
RUNNER="221534a0af9a62dffe462857c5440601232b10ac90eaa3ad106e8e9d5c4517bf"
MODELS="db4dfd195ad9292222c71120687c6792b1f8fa5cbd176afbba8842ed57f0d3c0"
PROTOCOL="057fb7e9e59123e9c139ccd324e9b9e5f9403d3462eb2fd8c8849c109e4b976a"
COUNTS={"twse":914,"tpex":589}
LIMIT=16*1024*1024

def need(ok,reason):
    if not ok:
        raise ValueError(reason)

def digest(obj):
    return hashlib.sha256(enc(obj)).hexdigest()

def load(path):
    return json.loads(read_bounded(path,LIMIT))

def key(row):
    m,s=row["market"],row["stock_id"]
    need(m in COUNTS and isinstance(s,str) and re.fullmatch(r"[1-9][0-9]{3}",s)
         and s not in ("1589","1808"),"STOCK_IDENTITY")
    return m,s

def index(rows):
    out={key(r):r for r in rows}
    need(len(out)==len(rows),"DUPLICATE_STOCK")
    return out

def instant(s):
    d=datetime.fromisoformat(s)
    need(d.utcoffset() is not None,"TIMEZONE_REQUIRED")
    return d

def verify_chronology(captured,archived):
    need(START<=instant(captured)<=instant(archived)<END,"LEGACY_CHRONOLOGY")

def source_url(m,url):
    u=urlsplit(url)
    expected={"twse":("www.twse.com.tw","/rwd/zh/afterTrading/MI_INDEX",
                       {"date":["20261130"],"type":["ALLBUT0999"],"response":["json"]}),
              "tpex":("www.tpex.org.tw","/www/zh-tw/afterTrading/otc",
                       {"date":["2026/11/30"],"type":["EW"],"response":["json"]})}
    host,path,query=expected[m]
    need(u.scheme=="https" and u.netloc==host and u.path==path
         and not u.fragment and parse_qs(u.query,strict_parsing=True)==query,"SOURCE_URL")

def official_day(obj):
    parts=re.findall(r"\d+",str(obj["date"]))
    if len(parts)==1:
        d=parts[0]
        parts=[d[:-4],d[-4:-2],d[-2:]]
    y,m,d=map(int,parts)
    if y<1911:
        y+=1911
    return datetime(y,m,d).date().isoformat()

def verify_receipt(inc,r,archived):
    m=r["market"]
    root=(inc/"v51-forward-official-captures").resolve()
    path=(inc/r["cache_file"]).resolve()
    need(path.parent==root and path.suffix==".json","SOURCE_PATH")
    a=load(path)
    raw=base64.b64decode(a["raw_base64"],validate=True)
    need(len(raw)<=10_000_000 and hashlib.sha256(raw).hexdigest()==a["raw_sha256"]==r["raw_sha256"]
         and a["market"]==m and a["date"]==r["date"]==SIGNAL
         and a["captured_at"]==r["captured_at"] and r["valid_rows"]==COUNTS[m],"SOURCE_RECEIPT")
    verify_chronology(r["captured_at"],archived)
    source_url(m,a["url"])
    obj=json.loads(raw.decode("utf-8-sig"))
    need(str(obj.get("stat","")).lower()=="ok" and official_day(obj)==SIGNAL,"SOURCE_DATE_STATUS")
    return {"market":m,"raw_sha256":r["raw_sha256"],"captured_at":r["captured_at"],"valid_rows":r["valid_rows"]}

def verify_ranking(predictions,portfolios):
    need(len(portfolios)==2 and {r["market"] for r in portfolios}==set(COUNTS),"PORTFOLIO_ROSTER")
    for p in portfolios:
        rows=[r for r in predictions if r["market"]==p["market"]]
        need(all(type(r["score"]) in (float,int) and math.isfinite(r["score"]) for r in rows),"NONFINITE_SCORE")
        ordered=sorted(rows,key=lambda r:(-r["score"],r["stock_id"]))
        need([r["rank"] for r in ordered]==list(range(1,len(rows)+1)),"RANK_DRIFT")
        need(len(rows)>=20 and p["eligible_stocks"]==len(rows) and p["weight_per_position"]==.05
             and p["top20"]==ordered[:20],"PORTFOLIO_DRIFT")

def audit(inc):
    inc=Path(inc)
    path=inc/"v51-prediction-archives"/("prospective-research-"+SIGNAL+".json")
    envelope=load(path)
    p=envelope["payload"]
    need(digest(p)==envelope["payload_sha256"]==PIN,"PINNED_ARCHIVE_DRIFT")
    need(p["archive_type"]=="LOCAL_PROSPECTIVE_RESEARCH_CANDIDATE"
         and p["signal_date"]==SIGNAL and p["expected_entry_date"]==ENTRY
         and p["runner_sha256"]==RUNNER and p["models_sha256"]==MODELS
         and p["protocol_sha256"]==PROTOCOL,"ARCHIVE_IDENTITY")
    need(all(p[k] is False for k in ("trade_authorized","approved_for_live_use",
              "counts_as_forward_evaluation","timestamp_independently_verified",
              "listing_eligibility_independently_verified")),"ARCHIVE_SAFETY")
    verify_chronology(p["archived_at"],p["archived_at"])
    frozen=load(inc/"v51-frozen-research-models-20261128-183432-931713.json")
    models=frozen["private_frozen_models"]
    need(len(models)==8 and digest(models)==MODELS
         and digest(frozen["forward_evaluation_protocol"])==PROTOCOL,"LEGACY_MODEL_DRIFT")
    technical=[m for m in models if m["cohort"]=="TECHNICAL_BASELINE"]
    need(len(technical)==2 and {m["market"] for m in technical}==set(COUNTS),"LEGACY_MODEL_ROSTER")
    model_map={m["market"]:m for m in technical}
    need(all(m["factor_count"]==12 and len(set(m["feature_names"]))==12
             and m["research_only"] is True and m["trade_authorized"] is False for m in technical),"LEGACY_MODEL_SAFETY")
    features=p["private_features"]
    predictions=p["private_predictions"]
    need(digest(features)==p["feature_rows_sha256"]
         and digest(predictions)==p["prediction_rows_sha256"],"ROW_DIGEST")
    f=index(features)
    pred=index(predictions)
    gaps=index(p["historical_exclusions"]+p["additional_exclusions"])
    need(f.keys()==pred.keys() and len(f)==1503 and len(gaps)==32 and not f.keys()&gaps.keys()
         and Counter(m for m,s in f)==COUNTS,"ROSTER_DRIFT")
    for k,r in f.items():
        m=model_map[k[0]]
        x=r["technical_smc_features"]
        q=pred[k]
        need(set(x)==set(m["feature_names"]) and all(type(v) in (int,float) and math.isfinite(v) for v in x.values())
             and r["signal_date"]==q["signal_date"]==SIGNAL
             and r["trade_authorized"] is q["trade_authorized"] is False
             and r["research_only"] is True and q["feature_sha256"]==digest(r)
             and q["model_sha256"]==digest(m),"FEATURE_PREDICTION_BINDING")
    reasons=Counter(r["reason"] for r in gaps.values())
    need(reasons=={"ORIGINAL_PREFIX_HASH_REVIEW":26,"INCREMENT_WINDOW_INCOMPLETE":3,
                   "HISTORICAL_SNAPSHOT_MISSING":3},"GAP_DRIFT")
    verify_ranking(predictions,p["private_portfolios"])
    receipts=p["source_receipts"]
    need(len(receipts)==2 and {r["market"] for r in receipts}==set(COUNTS),"CAPTURE_ROSTER")
    captures=[verify_receipt(inc,r,p["archived_at"]) for r in receipts]
    multi=inc/"v51-multifactor-archives"/("prospective-research-"+SIGNAL+".json")
    return {"status":"PINNED_LEGACY_ARCHIVE_INTEGRITY_PASS","signal_date":SIGNAL,
            "archived_at":p["archived_at"],"payload_sha256":PIN,"predictions_by_market":COUNTS,
            "predictions_verified":len(pred),"portfolio_positions_verified":40,
            "excluded_stocks":len(gaps),"gap_reasons":dict(reasons),"source_receipts_verified":captures,
            "legacy_model_hashes_verified":True,"feature_prediction_bindings_verified":True,
            "multifactor_same_date_archive_exists":multi.is_file(),"multifactor_archive_verified":False,
            "numerical_model_scores_recomputed":False,"local_timestamp_independently_attested":False,
            "official_rows_reparsed_into_features":False,"independent_forward_periods_approved":0,
            "new_predictions_issued":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",required=True,type=Path)
    a=parser.parse_args()
    print(json.dumps(audit(a.root/"v51-institutional-incremental"),indent=2,allow_nan=False))
