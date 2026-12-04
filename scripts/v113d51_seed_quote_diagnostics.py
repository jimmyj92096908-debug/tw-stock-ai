"""V113D5.1: exact old-seed/new-source quote diagnosis, offline only.

Does not change a seed, promote features, weaken exact equality, or choose
between different source vintages. Public stock IDs and field names only in
the report; no decrypted history or raw prices are emitted.
"""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from scripts import v113d5_week_offline_feature_replay as a

w=a.w;v=a.v;seed=a.seed;daily=a.daily;full=a.full;require=a.require
DAY=a.DATES[0]
OHLC=("open","high","low","close")
FIELDS=(*OHLC,"volume")

def differences(item,bar):
    if bar is None:return ["missing_or_scope_mismatch"]
    k=item["market"],item["stock_id"]
    require((bar["market"],bar["stock_id"])==k,"QUOTE_IDENTITY")
    try:
        scale=Fraction(*map(int,item["scale"]))
        expected=w.tech.extended_bar(bar,1,scale)
        o,_,_,c=w.tech.scaled_prices(bar)
    except (ValueError,ArithmeticError,TypeError,KeyError):
        return ["invalid_quote"]
    last=item["adjusted"][-1]
    raw=item["raw20"][-1]
    require(last[0]==raw[0]==DAY,"SEED_DATE")
    out=[name for i,name in enumerate(FIELDS,1) if last[i]!=expected[name]]
    out.extend(name for i,(name,value) in enumerate(
        (("raw_open",o),("raw_close",c),("raw_volume",bar["volume"])),1) if raw[i]!=value)
    return out

def candidate(m,k,prices):
    return prices["twse","quote"].get(k) if m=="twse" else full.signal_bar(
        prices["tpex","full"].get(k),prices["tpex","regular"].get(k))

def diagnose(records,old_prices,new_source):
    new_prices=new_source["prices"]
    affected=new_source["affected"]
    counts={m:Counter() for m in a.MARKETS}
    detail=[]
    previous=None
    for item in records:
        m,s=item["market"],item["stock_id"];k=m,s
        require(m in counts and (previous is None or previous<k),"SEED_ORDER")
        previous=k
        c=counts[m];c["seed_rows"]+=1
        old= differences(item,candidate(m,k,old_prices))
        new= differences(item,candidate(m,k,new_prices))
        c["original_exact" if not old else "original_mismatch"]+=1
        c["recovered_exact" if not new else "recovered_mismatch"]+=1
        if k in affected:c["observed_action"]+=1
        if not old and new:c["original_exact_recovered_mismatch"]+=1
        if old or new or k in affected:
            detail.append({"market":m,"stock_id":s,"original_differences":old,
                "recovered_differences":new,"observed_action":k in affected})
    return {m:dict(c) for m,c in counts.items()},detail

def run(root,supplement,folder,secret):
    sources=a.load_week(folder)
    cal=list(daily.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]=="2026-11-27","CALENDAR")
    cal.append(DAY)
    path=root/daily.SEED_FILE
    require(not v.p._is_reparse(path) and path.stat().st_size==daily.SEED_BYTES,"SEED_FILE")
    records=[]
    footer=seed.readback(path,secret,cal,a.seed_proof(),on_record=records.append)
    require(footer["seed_records_sha256"]==daily.SEED_PIN
        and footer["issuer_counts"]=={"twse":903,"tpex":583}
        and len(records)==1486,"SEED_AUTHENTICATION")
    # Reuse the original hash-validated quote archive which created the seed.
    # The original TPEx full-scope candidate is byte-pinned by WEEK_SHA and
    # the seed module's original November 30 full-scope witness.
    original,evidence=full.market_prices(root/"v51-institutional-incremental")
    require({x["market"]:x["raw_sha256"] for x in evidence}==full.PRICE_PINS,"ORIGINAL_PRICE_PIN")
    report=v.c.b.a.pinned(folder/"report.json",a.WEEK_SHA,4*1024*1024)
    row=next(z for z in report["entries"] if a.r.key_of(z)==(DAY,"tpex","full"))
    require(row["raw_sha256"]==seed.NEW_PINS[DAY][0] and row["size"]==seed.NEW_PINS[DAY][1],"ORIGINAL_FULL_SCOPE_PIN")
    old_prices={("twse","quote"):{k:b for k,b in original.items() if k[0]=="twse"},
        ("tpex","regular"):{k:b for k,b in original.items() if k[0]=="tpex"},
        ("tpex","full"):sources[DAY]["prices"]["tpex","full"]}
    counts,detail=diagnose(records,old_prices,sources[DAY])
    original_bad=sum(x.get("original_mismatch",0) for x in counts.values())
    recovered_bad=sum(x.get("recovered_mismatch",0) for x in counts.values())
    actions=sum(x.get("observed_action",0) for x in counts.values())
    return {"status":"V113D51_SEED_QUOTE_DIAGNOSTICS_COMPLETE",
        "date":DAY,"week_source_sha256":a.WEEK_SHA,"seed_records_sha256":daily.SEED_PIN,
        "seed_authenticated":True,"original_source_pins_verified":True,
        "seed_rows":len(records),"original_mismatch_rows":original_bad,
        "recovered_mismatch_rows":recovered_bad,"observed_action_seed_rows":actions,
        "original_all_exact":original_bad==0,
        "recovered_all_exact":recovered_bad==0,
        "counts_by_market":counts,"differences":detail,
        "source_vintage_selected":False,"exact_comparison_preserved":True,
        "feature_recomputation_executed":False,"full_snapshot_reopened":False,
        "real_vaults_opened":1,"http_requests":0,"model_fit_runs":0,
        "actual_predictions_issued":0,"approved_training_rows":0,
        "approved_total_return_rows":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","sources","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    dirs=[x.calendar_supplement.absolute(),x.sources.absolute()]
    require(all(q.parent==root for q in dirs+[out])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents,*dirs))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:secret=seed.secret_from_key(key)
    finally:del key
    try:r=run(root,*dirs,secret)
    finally:del secret
    raw=a.e.t.json_bytes(r)
    require(len(raw)<=1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**r,"differences":r["differences"][:20],
        "difference_detail_total":len(r["differences"]),
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
