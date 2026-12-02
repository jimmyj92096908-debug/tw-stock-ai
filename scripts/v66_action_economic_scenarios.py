"""Seven isolated corporate-action gross entitlement scenarios; never training labels."""
import argparse
from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
from scripts import v65_validation_reduction_economics as v65
from scripts import v62_validation_endpoint_research as v62
from scripts.v51_issuer_depth import load_frozen_calendar

# Published terms transcribed from dated announcements, not inferred from prices.
# Reprints are candidate evidence, not independently authenticated issuer originals.
# market, last old trade, resume, shares per old share, cash per old share, scheduled payment, source
TERMS = {
    "3290": ("tpex","2025-08-13","2025-08-25","0.7","3","2025-08-29",
             "https://www.tpex.org.tw/storage/eb_data/11407/11400059971.html"),
    "2101": ("twse","2025-09-03","2025-09-15","0.880086564","1.19913436","2025-09-15",
             "https://www.nstock.tw/news/article_c?id=20250820-070907090000"),
    "4414": ("twse","2025-07-02","2025-07-14","0.26345461","0",None,
             "https://fubon-ebrokerdj.fbs.com.tw/z/zf/zfz/zfz_3777B7D5-7FD5-4063-BA90-7FA85B0CFC64.djhtm"),
    "9927": ("twse","2025-11-12","2025-11-24","0.717194904","2.82805096","2025-12-01",
             "https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=235469cd-4beb-4eeb-84d6-a24fc132d81b"),
    "4763": ("twse","2025-06-18","2025-06-30","10","0",None,
             "https://goodinfo.tw/tw/StockAnnounceList.asp?STOCK_ID=4763"),
    "2327": ("twse","2025-08-13","2025-08-25","4","0",None,
             "https://news.cnyes.com/news/print/6081018"),
    "8422": ("twse","2025-11-05","2025-11-17","10","0",None,
             "https://news.cnyes.com/news/print/6232075"),
}
SUPPLEMENTARY = {
    "3290": "Issuer exchange plan 2025-07-21; scheduled refund 2025-08-29",
    "2101": "Issuer exchange plan 2025-07-17; scheduled refund 2025-09-15",
    "4414": "Loss reduction; corrected issuer notice 2025-07-03",
    "9927": "https://www.nstock.tw/news/article_m?id=368716",
    "4763": "Issuer exchange plan 2025-06-03 19:02:03; nominal 10 to 1; 98914667 to 989146670 shares",
    "2327": "Issuer notice 2025-07-29; nominal 10 to 2.5; 518241455 to 2072965820 shares",
    "8422": "Issuer exchange plan 2025-10-16 16:44:13; nominal 10 to 1; 113679605 to 1136796050 shares",
}
def value(entry, exit_price, ratio, cash):
    v62.require(entry>0 and exit_price>0 and ratio>0 and cash>=0,"ECONOMICS")
    return (ratio*exit_price+cash)/entry-1

def reference(old, published, ratio, cash):
    v62.require(old>cash>=0 and ratio>0 and published>0,"REFERENCE_INPUT")
    # TWSE official reduction calculator truncates after two decimal places:
    # https://www.twse.com.tw/zh/announcement/reduction/cal2.html
    # All four frozen reference rows match this exact-cent convention.
    # Do not confuse the reference price with the tick-rounded auction base.
    cents = ((old-cash)*100/ratio).__floor__()
    return published == F(cents, 100)

def payment_state(cash, payment, end):
    if not cash:
        return "NO_GENERAL_CASH_REFUND"
    if payment is None:
        return "PAYMENT_SCHEDULE_UNKNOWN"
    if payment>end:
        return "SCHEDULED_AFTER_EXIT_RECEIVABLE_ONLY"
    if payment==end:
        return "SCHEDULED_ON_EXIT_RECEIPT_TIME_UNVERIFIED"
    return "SCHEDULED_BEFORE_EXIT_RECEIPT_UNVERIFIED"

def run(root,evidence,supplement,key):
    p=v65.run(root,evidence,supplement,key)
    paths=p["focused_paths"]
    v62.require(len(paths)==7 and {x["stock_id"] for x in paths}==set(TERMS),"FOCUSED_SCOPE")
    raw={x["event"][1]:x for x in p["reduction_raw_evidence"]}
    v62.require(set(raw)=={"3290","2101","4414","9927"},"REDUCTION_SCOPE")
    calendar=load_frozen_calendar(evidence,supplement)
    wanted=set()
    for row in paths:
        s=row["stock_id"]
        m,last,resume,*_=TERMS[s]
        v62.require(row["market"]==m and row["entry_date"]<=last<resume<=row["exit_date"],
                    "EVENT_BOUNDARY")
        v62.require(calendar[calendar.index(last)+1]==row["halt_dates"][0]
                    and calendar[calendar.index(resume)-1]==row["halt_dates"][-1],"HALT_BOUNDARY")
        for d in (row["entry_date"],row["exit_date"],last,resume):
            wanted.add((m,s,d))
    bars={}
    def receive(row):
        m,s,d,sig=row
        if (m,s,d) in wanted:
            v62.require((m,s,d) not in bars,"DUPLICATE")
            bars[m,s,d]=tuple(map(int,sig.split(",")))
    footer=v62.verify(root/v62.NAME,key,calendar,v62.BASELINE,on_row=receive)
    v62.require(footer["rows_sha256"]==v62.SNAPSHOT_HASH,"SNAPSHOT_PIN")
    result=[]
    for row in paths:
        s=row["stock_id"]
        m,last,resume,r,c,pay,source=TERMS[s]
        ratio,cash=F(r),F(c)
        keys=[(m,s,d) for d in (row["entry_date"],row["exit_date"],last,resume)]
        observed=all(v62.valid_bar(bars.get(k)) for k in keys)
        ref=None
        if s in raw:
            v62.require(raw[s]["event"]==[m,s,resume,"CAPITAL_REDUCTION"]
                        and raw[s]["raw_row_count"]==1,"RAW_IDENTITY")
            fields,=raw[s]["raw_table_rows"]
            old=F(fields["最後交易日之收盤價格"] if m=="tpex" else fields["停止買賣前收盤價格"])
            published=F(fields["減資恢復買賣開始日參考價格"] if m=="tpex" else fields["恢復買賣參考價"])
            ref=reference(old,published,ratio,cash)
            if observed:
                ref=ref and F(bars[keys[2]][3],10000)==old
            if s!="4414":
                v62.require(10*ratio+cash==10,"CASH_CAPITAL_PARITY")
        else:
            v62.require(ratio in (4,10) and cash==0 and
                        len(row["notices"])==1 and
                        row["notices"][0]["interval"]["kind"]=="DENOMINATION_CHANGE" and
                        row["notices"][0]["interval"]["resume_exclusive"]==resume,"SPLIT_IDENTITY")
        scenario=None
        if observed and ref is not False:
            entry=F(bars[keys[0]][0],10000)
            exit_price=F(bars[keys[1]][3],10000)
            scenario={"raw_price_ratio":str(exit_price/entry-1),
                      "gross_entitlement_return_fraction":str(value(entry,exit_price,ratio,cash))}
        result.append({"stock_id":s,"market":m,"signal_date":row["signal_date"],
                       "entry_date":row["entry_date"],"exit_date":row["exit_date"],
                       "new_shares_per_old":r,"cash_per_old":c,"resume":resume,
                       "scheduled_payment":pay,"payment_state":payment_state(cash,pay,row["exit_date"]),
                       "source_url":source,"supplementary_source":SUPPLEMENTARY[s],
                       "source_vintage_authenticated":False,"all_four_bars_valid":observed,
                       "reference_and_old_close_parity":ref,"scenario":scenario,
                       "actual_cash_receipt_verified":False,"training_eligible":False,"total_return":None})
    return {"status":"V66_ACTION_ECONOMIC_SCENARIOS_COMPLETE","reviewed_paths":len(result),
            "scenario_count":sum(x["scenario"] is not None for x in result),
            "reference_parity_count":sum(x["reference_and_old_close_parity"] is True for x in result),
            "payment_states":dict(Counter(x["payment_state"] for x in result)),
            "fractional_entitlement_not_executable_lot":True,"all_other_actions_coverage_verified":False,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
            "trade_authorized":False,"rows":result}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","evidence","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    v62.require(out.parent==root and out.suffix==".json" and
                not any(v62._is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.evidence.absolute(),a.calendar_supplement.absolute(),key)
    finally:
        del key
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},indent=2))

if __name__=="__main__":
    main()
