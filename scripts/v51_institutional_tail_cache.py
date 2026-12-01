"""Validate ten local institutional tail cache candidates without changing frozen data."""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from scripts.v51_institutional_cache_replay import read,iso
from scripts.v51_institutional_cache_inventory import decode,describe,LIMIT
from scripts.v51_institutional_gap_retrieve import URLS,parameters,tpex_template,inspect
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_research_snapshot import enc

DATES=("2026-11-20","2026-11-23","2026-11-24","2026-11-25","2026-11-26")
MARKETS=("twse","tpex")
FEATURE_SHA="845d944cb4830c5b34a2008695e5eaeb246d88d0836d91cfd3d2b27ca7206ebc"

def check_prior(r):
    if (r.get("status")!="HISTORICAL_FEATURE_PARITY_AND_CUTOFF_GAP_DIAGNOSTIC_COMPLETE"
        or r.get("keyed_feature_sha256")!=FEATURE_SHA or r.get("research_rows")!=1005064
        or r.get("latest_eligible_signal_date")!="2026-11-20"
        or r.get("historical_cohort_rows")!=1457 or r.get("dual_score_parity_rows")!=2914
        or r.get("historical_cohort_sha256")!="9921281c8ee7c427908d3948d1a2adfabb6e9995d62ed4384a45bdc619c0e4d4"
        or r.get("price_reference_cutoff")!="2026-11-27" or r.get("cutoff_eligible_model_cohort_rows")!=0
        or r.get("model_release")!="BLOCKED"):
        raise ValueError("PRIOR_BRIDGE_DRIFT")
    if any(r["cutoff_diagnostics"][m]["missing_daily_institutional_dates"]!=list(DATES) for m in MARKETS):
        raise ValueError("MISSING_DATES_DRIFT")

def envelope(m,d,obj,template):
    if not isinstance(obj,dict):
        raise ValueError("ENVELOPE_NOT_OBJECT")
    if not isinstance(obj.get("raw_base64"),str):
        raise ValueError("NO_EMBEDDED_RAW_BASE64")
    raw=base64.b64decode(obj["raw_base64"],validate=True)
    sha=hashlib.sha256(raw).hexdigest()
    if not 0<len(raw)<=LIMIT or obj.get("sha256")!=sha:
        raise ValueError("EMBEDDED_DIGEST_NOT_BOUND")
    if not isinstance(obj.get("url"),str):
        raise ValueError("SOURCE_URL_MISSING")
    u=urlsplit(obj["url"])
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    if (u.scheme+"://"+u.netloc+u.path!=URLS[m] or u.fragment
        or len(dict(q))!=len(q) or dict(q)!=parameters(m,d,template)):
        raise ValueError("SOURCE_ENDPOINT_OR_PARAMETERS")
    if "date" in obj and iso(obj["date"])!=d:
        raise ValueError("ENVELOPE_DATE_MISMATCH")
    if "market" in obj and obj["market"]!=m:
        raise ValueError("ENVELOPE_MARKET_MISMATCH")
    counts=inspect(raw,m,d)
    if counts.get("ARITHMETIC_MATCH",0)<500:
        raise ValueError("IMPLAUSIBLY_SMALL_MARKET")
    return sha,decode(raw),counts

def scan(root,template):
    inc=root/"v51-institutional-incremental"
    result=[]
    admitted={m:{} for m in MARKETS}
    for m in MARKETS:
        for d in DATES:
            path=inc/(m+"-"+d+".json.gz")
            rec={"market":m,"date":d,"filename":path.name}
            try:
                sha,_,obj=read(path,root)
                rec["file_sha256"]=sha
                if isinstance(obj,dict):
                    rec["envelope_keys"]=sorted(obj)[:80]
                else:
                    rec["root_type"]=type(obj).__name__
                body_sha,body,counts=envelope(m,d,obj,template)
                rec.update(status="HASH_BOUND_ARITHMETIC_CANDIDATE",body_sha256=body_sha,counts=counts)
                admitted[m][d]=body
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError) as e:
                code=str(e)
                rec.update(status="UNRESOLVED",error_type=type(e).__name__,
                           error_code=code if code.isascii() and code.isupper() and len(code)<=80 else None)
            result.append(rec)
    return result,admitted

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","prior-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("OUTPUT_EXISTS")
    prior=read_bounded(a.prior_report,LIMIT)
    check_prior(json.loads(prior))
    template=tpex_template(a.root)
    rows,admitted=scan(a.root,template)
    result={"status":"INSTITUTIONAL_TAIL_CACHE_REVIEW_COMPLETE","prior_report_sha256":hashlib.sha256(prior).hexdigest(),
            "expected_market_dates":10,"verified_candidate_market_dates":sum(map(len,admitted.values())),
            "admitted_dates_by_market":{m:sorted(v) for m,v in admitted.items()},
            "remaining_dates_by_market":{m:[d for d in DATES if d not in admitted[m]] for m in MARKETS},
            "entries":rows,"entries_sha256":hashlib.sha256(enc(rows)).hexdigest(),
            "original_cache_not_written":True,"historical_training_features_not_changed":True,
            "strict20_windows_not_recomputed":True,"independent_source_authentication":False,
            "historical_publication_time_verified":False,"new_predictions_issued":0,
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
