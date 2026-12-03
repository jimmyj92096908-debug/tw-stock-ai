"""Offline TPEx historical column mapping and same-date control parity.
No data retrieval, historical publication claims, or approved training rows.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import hmac
import json
from pathlib import Path
from scripts import v86_tpex_history_source_pilot as v86
from scripts import v85_credit_continuity_diagnostics as v85
from scripts import v84_twse_credit_sbl_history_pilot as v84
from scripts import v83_credit_balance_reconciliation as v83
from scripts import v82_tpex_sbl_candidates as v82
from scripts import v81_sbl_source_candidates as sbl
from scripts import v80_credit_source_candidates as credit
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v51_continuation_seed import _is_reparse,secret_from_key
from scripts.v67_validation_research_bounds import require

PARENT="v86-tpex-history-repaired-20261203-125527-126.v51seed"
PIN="c2f38ee61d22e498c6e8be1d10edfc77221cdd0e5875f1d797b2d63bf2f947e8"
SIZE=6156
PINS={
 ("2026-12-02","credit"):("8932a19e8023b4ad1487bd4b6f73625a0f45279b841b2d326e3b344859dbbb47",107523,925),
 ("2026-12-02","sbl"):("5068efd352c671aed6c89b609c4d02239f728ab8b58e87f0b7fcae435f05fd64",96813,936),
 ("2026-11-23","credit"):("6bca1cddc63ab4b08875a73460b75828752b7708497a4b3c78cfe4956d3f3368",107620,923),
 ("2026-11-23","sbl"):("7b7a729e6fd0ca546e27bea4fb3bc7650a99cacd921e8970a90b4ffc86798c82",97628,935)}
CREDIT_FIELDS=("代號","名稱","前資餘額(張)","資買","資賣","現償","資餘額","資屬證金","資使用率(%)","資限額",
               "前券餘額(張)","券賣","券買","券償","券餘額","券屬證金","券使用率(%)","券限額","資券相抵(張)","備註")
SBL_FIELDS=("股票代號","股票名稱","前日餘額","賣出","買進","現券","當日餘額","限額","前日餘額",
            "當日賣出","當日還券","當日調整數額","當日餘額","次一營業日可借券賣出限額","備註")
FIELDS={"credit":CREDIT_FIELDS,"sbl":SBL_FIELDS}
NAMES={"credit":credit.FACTORS,"sbl":sbl.FACTORS}

def table(raw,d,kind):
    require(kind in FIELDS and isinstance(raw,bytes) and 0<len(raw)<=v86.MAX,"INPUT")
    obj=json.loads(raw.decode("utf-8-sig"))
    require(v86.check_status(obj)=="ok","STATUS")
    v86.validate_shape(v86.shape(obj),d)
    require(v86.normalize_date(obj["date"])==d and len(obj["tables"])==1,"TABLE_SCOPE")
    t=obj["tables"][0]
    require(v86.normalize_date(t["date"])==d and tuple(t["fields"])==FIELDS[kind],"EXACT_HEADER")
    rows=t["data"]
    require(all(isinstance(r,list) and len(r)==len(FIELDS[kind]) and isinstance(r[0],str) for r in rows),"ROW_WIDTH")
    return rows

def credit_row(r,d):
    mp,mbuy,msell,mredeem,mb,ml,sp,ssell,sbuy,sredeem,sb,sl,offset=[credit.integer(r[i]) for i in (2,3,4,5,6,9,10,11,12,13,14,17,18)]
    ms=v83.reconcile(mp,mbuy,msell,mredeem,mb,offset)
    ss=v83.reconcile(sp,ssell,sbuy,sredeem,sb,offset)
    return {"market":"tpex","stock_id":r[0].strip(),"report_date":d,
            "previous_margin":mp,"current_margin":mb,"previous_short":sp,"current_short":sb,
            "reported_offset":offset,"margin_arithmetic":ms,"short_arithmetic":ss,
            "margin_limit":ml,"short_limit":sl,
            "values":[credit.ratio(mb,ml),credit.ratio(sb,sl),credit.ratio(sb,mb),
                      credit.ratio(mb,mp,True) if ms in ("DIRECT_MATCH","BOTH_MATCH_ZERO_OFFSET") else None,
                      credit.ratio(sb,sp,True) if ss in ("DIRECT_MATCH","BOTH_MATCH_ZERO_OFFSET") else None]}

def parse(raw,d,kind,roster):
    source=table(raw,d,kind)
    seen=set()
    rows=[]
    blocked=Counter()
    for r in source:
        sid=r[0].strip()
        if roster.get(sid)!="tpex":
            continue
        require(sid not in seen and sid not in ("1589","1808"),"DUPLICATE_OR_EXCLUDED")
        seen.add(sid)
        try:
            c=credit_row(r,d) if kind=="credit" else {**sbl.candidate(r),"market":"tpex","report_date":d}
        except ValueError as exc:
            blocked[str(exc)]+=1
            continue
        rows.append(c)
    n=sum(m=="tpex" for m in roster.values())
    blocked["NO_SOURCE_ROW"]+=n-len(seen)
    require(len(rows)+sum(blocked.values())==n,"CONSERVATION")
    stats={"source_rows":len(source),"roster_rows":n,"matched":len(seen),"reviewed":len(rows),
           "blocked":dict(blocked),"candidate_rows":sum(any(v is not None for v in r["values"]) for r in rows),
           "numeric_counts":{f:sum(r["values"][i] is not None for r in rows) for i,f in enumerate(NAMES[kind])}}
    if kind=="credit":
        for k in ("margin_arithmetic","short_arithmetic"):
            stats[k]=dict(Counter(r[k] for r in rows))
    return sorted(rows,key=lambda r:r["stock_id"]),stats

def compare(old,new,fields):
    a,b=v85.index(old),v85.index(new)
    counts=Counter()
    issues=[]
    for sid in sorted(set(a)|set(b)):
        x,y=a.get(sid),b.get(sid)
        if x is None or y is None:
            reason="NEW_ONLY" if x is None else "OLD_ONLY"
            counts[reason]+=1
            issues.append({"stock_id":sid,"reason":reason,"old":x,"new":y})
            continue
        diff=[k for k in fields if x[k]!=y[k]]
        counts["DIFFERENT" if diff else "MATCH"]+=1
        if diff:
            issues.append({"stock_id":sid,"reason":"DIFFERENT","fields":diff,"old":x,"new":y})
    return {"counts":dict(counts),"exact_parity":not issues},issues

def numeric(rows):
    return [r for r in rows if any(v is not None for v in r["values"])]

def replay(root,secret):
    p=root/PARENT
    raw=v85.safe_read(p,MAX_STATE+100)
    meta=file_meta(root,p,MAX_STATE+100)
    require(len(raw)==SIZE and hashlib.sha256(raw).hexdigest()==PIN and meta["sha256"]==PIN,"V86_PIN")
    obj=open_state(raw,hmac.digest(secret,b"V86 TPEx history source pilot v1","sha256"))
    r=obj["report"]
    require(obj["schema"]=="V86_TPEX_HISTORY_SOURCE_PILOT_V1" and obj["research_only"] is True
            and r["status"]=="V86_TPEX_HISTORY_SOURCE_PILOT_COMPLETE" and r["date_bound_source_shapes"]==4
            and r["dates"]==list(v86.DATES) and r["first_failure"] is None
            and r["v85_parent"]==v86.parent(root,secret) and r["model_release"]=="BLOCKED"
            and r["trade_authorized"] is False and r["approved_training_rows"]==r["candidate_rows"]==0,"V86_SCOPE")
    folder=root/(p.stem+"-sources")
    require(v85.read_json(folder/"report.json")=={**r,"archive":meta},"PARENT_REPORT")
    receipts=r["source_receipts"]
    require([(x["requested_date"],x["kind"]) for x in receipts]==list(PINS),"RECEIPT_ORDER")
    sources={}
    for x in receipts:
        d,k=x["requested_date"],x["kind"]
        sha,size,n=PINS[d,k]
        url,params=v86.job(k,d)
        require(x["status"]=="DATE_BOUND_SHAPE_CAPTURED" and x["url"]==url and x["params"]==params
                and x["source_stat"]==x["status_gate"]=="ok" and x["date_bound"] is True
                and x["sha256"]==sha and x["bytes"]==size and x["table_rows"]==n,"RECEIPT_SCOPE")
        name=d+"-"+k
        require(v85.read_json(folder/(name+".receipt.json"))==x,"RECEIPT_PARITY")
        data=v85.safe_read(folder/(name+".json"),v86.MAX)
        require(len(data)==size and hashlib.sha256(data).hexdigest()==sha,"RAW_PIN")
        shape=v86.shape(json.loads(data.decode("utf-8-sig")))
        require(shape==x["source_shape"] and all(x[a]==b for a,b in v86.validate_shape(shape,d).items()),"SHAPE_PARITY")
        sources[d,k]=data
    return sources

def run(root,secret,out):
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="tpex" for m in roster.values())==528,"ROSTER")
    raw=replay(root,secret)
    c_raw=v82.pinned(root,v82.V80+"-sources","tpex.json",v82.PINS["tpex"])
    oldc,cm=v83.audit_market("tpex",c_raw,roster)
    olds,sm=v82.parse(v82.pinned(root,v83.TP_FOLDER,"source.csv",v83.TP_PIN),roster)
    require(len(oldc)==518 and len(numeric(oldc))==507 and len(olds)==502,"CONTROL_PRIOR_COUNTS")
    parsed={}
    stats={}
    for (d,k),data in raw.items():
        parsed[d,k],stats[d+"_"+k]=parse(data,d,k,roster)
    d=v86.DATES[0]
    cp,ci=compare(oldc,parsed[d,"credit"],("previous_margin","current_margin","previous_short","current_short",
                  "reported_offset","margin_arithmetic","short_arithmetic","values"))
    sp,si=compare(olds,numeric(parsed[d,"sbl"]),("previous","sold","returned","adjustment","balance","margin_short_balance","values"))
    # Explicit quota cross-check against old credit candidates; do not infer units.
    oldquota,_=credit.parse("tpex",c_raw,roster)
    oq=[{"stock_id":r["stock_id"],"margin_limit":r["reported_balances"]["margin_next_limit"],
         "short_limit":r["reported_balances"]["short_next_limit"]} for r in oldquota]
    nq=[r for r in parsed[d,"credit"] if r["stock_id"] in {x["stock_id"] for x in oq}]
    qp,qi=compare(oq,nq,("margin_limit","short_limit"))
    parity=cp["exact_parity"] and sp["exact_parity"] and qp["exact_parity"]
    cross={x:v84.crosscheck(parsed[x,"credit"],parsed[x,"sbl"]) for x in v86.DATES}
    summary={"status":"V87_TPEX_HISTORY_SEMANTIC_REPLAY_COMPLETE" if parity else "V87_TPEX_CONTROL_PARITY_BLOCKED",
             "v86_archive_sha256":PIN,"source_receipts_replayed":4,"roster_rows":528,"dates":list(v86.DATES),
             "control_credit":cp,"control_sbl":sp,"control_quota":qp,"control_value_parity_verified":parity,
             "batches":stats,"same_date_cross_source_diagnostics":cross,
             "historical_candidate_rows_after_control_gate":{k:stats[v86.DATES[1]+"_"+k]["candidate_rows"] if parity else 0 for k in NAMES},
             "control_parity_is_not_independent_publication_or_unit_certification":True,
             "nonadjacent_dates_not_used_for_continuity":True,"no_missing_imputation":True,
             "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
             "independent_time_verified":False,"units_independently_verified":False,"target_dates_roster_verified":False,
             "approved_training_rows":0,"approved_total_return_rows":0,"actual_predictions_issued":0,"model_fit_runs":0,
             "model_release":"BLOCKED","trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}
    obj={"schema":"V87_TPEX_HISTORY_SEMANTIC_REPLAY_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "research_only":True,"report":summary,"control_issues":{"credit":ci,"sbl":si,"quota":qi},
         "batches":[{"date":x,"kind":k,"rows":v} for (x,k),v in parsed.items()]}
    key=hmac.digest(secret,b"V87 TPEx historical semantic replay v1","sha256")
    sha=seal(out,key,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(v85.safe_read(out,MAX_STATE+100),key)==obj,"ARCHIVE_READBACK")
    return {**summary,"archive":meta}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed" and not out.exists() and not out.is_symlink()
            and not out.with_suffix(".json").exists() and not out.with_suffix(".json").is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,secret,out)
    finally:
        del secret
    v84.write_json(out.with_suffix(".json"),result)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    if not result["control_value_parity_verified"]:
        raise SystemExit(2)

if __name__=="__main__":
    main()
