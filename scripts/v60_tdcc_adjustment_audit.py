"""Read-only replay of exact saved TDCC source and nonzero adjustment arithmetic."""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from scripts import v51_tdcc_probe as td
from scripts.v51_issuer_3416_cash_capture import write_json

RAW_SHA="9669ee1d86ac17e636494c1f2d2b7d3cd260155da23d53290f5a46b67163ecdc"
CANDIDATE_SHA="fdccc5e62865068d57c531ab8dc476e85eed111e4d8e3354ffe8f325dd3c3ece"
STAMP="2026-12-01T18:48:55.018762+00:00"
SIZE=2408387
RECEIPT={"source":td.URL,"raw_sha256":RAW_SHA,"size":SIZE,"captured_at_utc":STAMP}

def arithmetic(s,m,rows):
    n,total,_=rows[17]
    count=sum(rows[i][0] for i in range(1,16))
    shares=sum(rows[i][1] for i in range(1,16))
    an,av,ap=rows[16]
    delta=total-shares
    relation=("ADD_SIGNED_ADJUSTMENT" if delta==av and av!=0 else
              "SUBTRACT_SIGNED_ADJUSTMENT" if delta==-av and av!=0 else
              "ZERO_SHARE_ADJUSTMENT" if delta==av==0 else "UNRECONCILED")
    return {"stock_id":s,"market":m,"tier_share_sum":shares,"reported_total_shares":total,
            "reported_adjustment_shares":av,"total_minus_tier_sum":delta,
            "share_relation":relation,"tier_holder_sum":count,"reported_total_holders":n,
            "reported_adjustment_holders":an,"holder_totals_match_without_adjustment":count==n,
            "reported_adjustment_pct":str(ap) if ap is not None else None,
            "adjustment_pct_matches_signed_share_ratio":None if ap is None else
                 abs(ap-Decimal(av)*100/total)<=Decimal(".01"),
            "tier_shares_exceed_reported_total":shares>total,
            "large_tier_shares_exceed_reported_total":sum(rows[i][1] for i in range(12,16))>total}

def replay(raw,receipt,prior,roster):
    if receipt!=RECEIPT or len(raw)!=SIZE or hashlib.sha256(raw).hexdigest()!=RAW_SHA:
        raise ValueError("TDCC_REPLAY_SOURCE_PIN")
    rows=[]
    r=td.parse(raw,roster,datetime.fromisoformat(STAMP),on_adjustment=lambda s,m,v:rows.append(arithmetic(s,m,v)))
    accepted=r.pop("rows")
    if (r["as_of_date"],r["source_rows"],r["source_security_codes"],r["roster_rows"],r["matched_verified_rows"],
        r["blocked_counts"],r["coverage_by_market"],td.digest(accepted),len(rows))!=(
        "2026-11-27",70329,4137,1429,1383,{"TDCC_NONZERO_ADJUSTMENT_REVIEW":46},
        {"twse":869,"tpex":514},CANDIDATE_SHA,46):
        raise ValueError("TDCC_REPLAY_COUNTS")
    if prior.get("status")!="TDCC_SOURCE_AND_CONCENTRATION_PROBE_COMPLETE" or prior.get("receipt")!=receipt or prior.get("candidate_rows_sha256")!=CANDIDATE_SHA or any(prior.get(k)!=v for k,v in r.items()):
        raise ValueError("TDCC_REPLAY_PRIOR")
    return {"status":"V60_TDCC_ADJUSTMENT_ARITHMETIC_AUDIT_COMPLETE",**r,
        "receipt":receipt,"candidate_rows_sha256":CANDIDATE_SHA,
        "adjustment_rows":rows,"relation_counts":dict(Counter(x["share_relation"] for x in rows)),
        "adjustment_market_counts":dict(Counter(x["market"] for x in rows)),
        "official_context_url":"https://www.tdcc.com.tw/portal/zh/smWeb/qryStock",
        "official_total_includes_unclaimed_odd_lots_or_payment_certificates":True,
        "official_adjustment_sign_semantics_independently_verified":False,
        "arithmetic_not_evidence_of_personal_trade_or_transfer":True,
        "earliest_local_observation_utc":STAMP,"historical_publication_time_verified":False,
        "newly_admitted_rows":0,"approved_training_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def validate_paths(root,output):
    """Existing inputs must be ordinary paths; only a new output leaf may be absent."""
    folder=root/"v51-tdcc-probe-first"
    inputs=(folder/"source.csv",folder/"receipt.json",folder/"report.json")
    if (output.parent.resolve()!=root.resolve() or output.suffix!=".json"
        or any(td._is_reparse(x) or not x.is_dir() for x in (root,*root.parents,folder))
        or any(td._is_reparse(x) or not x.is_file() for x in inputs)):
        raise ValueError("TDCC_REPLAY_PATH")
    # lstat sees dangling symlinks and Windows reparse points too. Only ENOENT
    # at the new leaf is allowed. write_json still opens exclusively with x.
    try:
        output.lstat()
    except FileNotFoundError:
        return folder
    raise ValueError("TDCC_REPLAY_PATH")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    folder=validate_paths(a.root,a.output)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=td.secret_from_key(load_archive_key_hex(a.vault))
    try:
        roster=td.roster_from_archive(a.root,secret)
    finally:
        del secret
    r=replay(td.read_bounded(folder/"source.csv",td.MAX),
        json.loads(td.read_bounded(folder/"receipt.json",16384)),
        json.loads(td.read_bounded(folder/"report.json",65536)),roster)
    write_json(a.output,r)
    print(json.dumps({k:v for k,v in r.items() if k!="adjustment_rows"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
