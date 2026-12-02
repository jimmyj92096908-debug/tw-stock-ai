"""Offline credit balance reconciliation and TPEx previous-balance candidates.
Two explicit arithmetic hypotheses are diagnostic, not official unit or
accounting certification. No new data retrieval, training, or backdating.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import hmac
import json
from pathlib import Path
from scripts import v80_credit_source_candidates as credit
from scripts import v81_sbl_source_candidates as sbl
from scripts import v82_tpex_sbl_candidates as tp
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

TP_FOLDER="v82-tpex-sbl-candidates-20261203-045549-047-sources"
TP_PIN=("d8989f5ff434bac90e85e4c7c2d91d3c54ddec60146e93bd8459e7de1e570c7a",99025)
FIELDS=credit.FACTORS
MATCHED={"twse":897,"tpex":518}
PRIOR={"twse":874,"tpex":507}
TP_KEYS=("MarginPurchaseBalancePreviousDay","MarginPurchase","MarginSales","CashRedemption","MarginPurchaseBalance",
         "ShortSaleBalancePreviousDay","ShortSale","ShortConvering","StockRedemption","ShortSaleBalance","Offsetting")
GOOD={"DIRECT_MATCH","OFFSET_SUBTRACTED_MATCH","BOTH_MATCH_ZERO_OFFSET"}

def reconcile(previous,added,removed,redeemed,current,offset):
    if any(x is None for x in (previous,added,removed,redeemed,current)):
        return "MISSING_COMPONENT"
    direct=previous+added-removed-redeemed
    a=direct==current
    b=offset is not None and direct-offset==current
    if a and b:
        return "BOTH_MATCH_ZERO_OFFSET"
    if a:
        return "DIRECT_MATCH"
    if b:
        return "OFFSET_SUBTRACTED_MATCH"
    return "UNRECONCILED"

def source_rows(m,raw,roster):
    obj=json.loads(raw.decode("utf-8-sig"))
    if m=="twse":
        matches=[t for t in [obj,*obj.get("tables",[])] if isinstance(t.get("fields"),list)
                 and tuple(t["fields"][:14])==credit.TW_FIELDS]
        require(len(matches)==1,"TWSE_DETAIL")
        t=matches[0]
        require(len(t["fields"]) in (14,16),"TWSE_WIDTH")
        seq=[(str(r[0]).strip(),r) for r in t["data"]]
    elif m=="tpex":
        require(isinstance(obj,list),"TPEX_DETAIL")
        seq=[(str(r["SecuritiesCompanyCode"]).strip(),r) for r in obj]
    else:
        raise ValueError("MARKET")
    result={}
    for sid,row in seq:
        if roster.get(sid)!=m:
            continue
        require(sid not in result and sid not in ("1589","1808"),"SOURCE_IDENTITY")
        result[sid]=row
    return result

def components(m,row):
    if m=="twse":
        v=[row[i] for i in (5,2,3,4,6,11,9,8,10,12)]
        v.append(row[14] if len(row)==16 else None)
    elif m=="tpex":
        require(all(k in row for k in TP_KEYS),"TPEX_PREVIOUS_SCHEMA")
        v=[row[k] for k in TP_KEYS]
    else:
        raise ValueError("MARKET")
    return [credit.integer(x) for x in v]

def review(m,sid,row,old):
    values=components(m,row)
    mp,mbuy,msell,mredeem,mb,sp,ssell,sbuy,sredeem,sb,offset=values
    ms=reconcile(mp,mbuy,msell,mredeem,mb,offset)
    ss=reconcile(sp,ssell,sbuy,sredeem,sb,offset)
    if old is not None:
        balances=old["reported_balances"]
        require((mb,sb)==(balances["margin"],balances["short"]),"OLD_BALANCE_PARITY")
        original=old["values"]
        if m=="twse":
            require((mp,sp)==(balances["margin_previous"],balances["short_previous"]),"OLD_PREVIOUS_PARITY")
            require(original[3:]==[credit.ratio(mb,mp,True),credit.ratio(sb,sp,True)],"OLD_CHANGE_PARITY")
        else:
            require(original[3:]==[None,None],"OLD_TPEX_SCOPE")
        first=list(original[:3])
    else:
        first=[None]*3
    # Unreconciled balances cannot produce a new admitted change candidate.
    changes=[credit.ratio(mb,mp,True) if ms in GOOD else None,
             credit.ratio(sb,sp,True) if ss in GOOD else None]
    return {"market":m,"stock_id":sid,"report_date":credit.DAY,"values":first+changes,
            "margin_arithmetic":ms,"short_arithmetic":ss,
            "previous_margin":mp,"previous_short":sp,"current_margin":mb,"current_short":sb,
            "reported_offset":offset,"prior_candidate":old is not None}

def audit_market(m,raw,roster):
    prior,meta=credit.parse(m,raw,roster)
    by={r["stock_id"]:r for r in prior}
    src=source_rows(m,raw,roster)
    require(set(by)<=set(src),"PRIOR_IDENTITY")
    result=[]
    errors=Counter()
    for sid,row in sorted(src.items()):
        try:
            rec=review(m,sid,row,by.get(sid))
        except ValueError as e:
            # Schema or old-parity errors are fatal; only bad numeric cells are quarantined.
            if str(e) not in ("CREDIT_NUMERIC","CREDIT_RANGE"):
                raise
            errors[str(e)]+=1
            continue
        result.append(rec)
    require(len(result)+sum(errors.values())==len(src),"ROW_CONSERVATION")
    require(len(src)==meta["matched_source_rows"],"MATCHED_PARITY")
    return result,{"prior_candidate_rows":len(prior),"matched_source_rows":len(src),
        "roster_rows":meta["roster_rows"],"missing_source_rows":meta["roster_rows"]-len(src),
        "numeric_quarantine":dict(errors),
        "margin_arithmetic_counts":dict(Counter(r["margin_arithmetic"] for r in result)),
        "short_arithmetic_counts":dict(Counter(r["short_arithmetic"] for r in result)),
        "factor_numeric_counts":{f:sum(r["values"][i] is not None for r in result) for i,f in enumerate(FIELDS)},
        "candidate_rows":sum(any(v is not None for v in r["values"]) for r in result)}

def run(root,secret,out):
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901,"ROSTER")
    raw={m:tp.pinned(root,tp.V80+"-sources",m+".json",p) for m,p in tp.PINS.items()}
    prior,t,old=tp.prior(root,roster)
    p,meta=tp.parse(tp.pinned(root,TP_FOLDER,"source.csv",TP_PIN),roster)
    require(len(t)==864 and len(p)==502,"SBL_PRIOR_COUNTS")
    a,b=tp.compare(prior["twse"],t),tp.compare(prior["tpex"],p)
    require(a=={"SBL_1000_TIMES_CREDIT":558,"BOTH_ZERO_UNINFORMATIVE":305,"NO_CREDIT_CANDIDATE":1}
            and b=={"SBL_1000_TIMES_CREDIT":335,"BOTH_ZERO_UNINFORMATIVE":165,"NO_CREDIT_CANDIDATE":2},"SBL_PARITY")
    rows=[]
    markets={}
    for m in ("twse","tpex"):
        rec,stats=audit_market(m,raw[m],roster)
        require(stats["matched_source_rows"]==MATCHED[m] and stats["prior_candidate_rows"]==PRIOR[m],"FROZEN_COUNTS")
        rows.extend(rec)
        markets[m]=stats
    require(len({(r["market"],r["stock_id"]) for r in rows})==len(rows),"IDENTITY")
    summary={"status":"V83_CREDIT_BALANCE_RECONCILIATION_COMPLETE","report_date":credit.DAY,
        "source_roster_date":"2026-12-01","roster_rows":len(roster),"reviewed_rows":len(rows),
        "markets":markets,"factor_names":list(FIELDS),
        "factor_numeric_counts":{f:sum(r["values"][i] is not None for r in rows) for i,f in enumerate(FIELDS)},
        "twse_credit_sbl_comparison":a,"tpex_credit_sbl_comparison":b,
        "arithmetic_hypotheses":["previous+added-removed-redeemed","previous+added-removed-redeemed-offset"],
        "change_ratios_require_arithmetic_match":True,"first_three_ratios_are_prior_candidates_only":True,
        "arithmetic_match_not_independent_accounting_certification":True,
        "source_raw_hashes":{**{m:v[0] for m,v in tp.PINS.items()},"twse_sbl":tp.SBL_PIN[0],"tpex_sbl":TP_PIN[0]},
        "units_independently_verified":False,"no_automatic_unit_conversion":True,
        "target_day_roster_verified":False,"historical_five_year_coverage_verified":False,
        "historical_publication_time_verified":False,"independent_time_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}
    obj={"schema":"V83_CREDIT_BALANCE_CANDIDATES_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "rows":rows,"fields":list(FIELDS),"report":summary.copy(),"research_only":True}
    k=hmac.digest(secret,b"V83 credit reconciliation candidates v1","sha256")
    sha=seal(out,k,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),k)==obj,"ARCHIVE_READBACK")
    return {**summary,"archive":meta}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed" and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,secret,out)
    finally:
        del secret
    with out.with_suffix(".json").open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
