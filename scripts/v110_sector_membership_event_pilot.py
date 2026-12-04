"""2023 TWSE announced classification changes; two-session research linkage, not membership admission."""
import argparse
from collections import Counter
import json
from pathlib import Path
from scripts import v110_sector_factor_archive as f

p=f.p
require=p.require
ARCHIVE_SHA="d5c817128df00c5197fa9a04601f2a5f305960e09a69ddd929949a37aa9c07b8"
SOURCE_URL="https://www.twse.com.tw/staticFiles/news/news/tsecnews/ff80808187bbc39d018842e461fe0189.pdf"
ANNOUNCED="2023-05-22"
BEFORE="2023-06-30"
EFFECTIVE="2023-07-03"
# Manually transcribed factual identifiers and categories from the three-page official notice.
# Page and listing notes retained; not a complete security roster.
GROUPS=(
    (1,"綠能環保","化學工業","3708"),
    (1,"綠能環保","其他","6581 6641 6806 6869 6873 8341 8422 8438 8473 9930 9955"),
    (2,"數位雲端","資訊服務業","3130"),
    (2,"數位雲端","其他","6165"),
    (2,"數位雲端","其他電子業","6689"),
    (2,"數位雲端","貿易百貨","8454"),
    (2,"運動休閒","貿易百貨","1432"),
    (2,"運動休閒","生技醫療業","1598 1736"),
    (2,"運動休閒","觀光事業","8462"),
    (2,"運動休閒","其他","4536 5306 6670 6768 8467 8478 9802 9904 9910 9914 9921"),
    (2,"居家生活","其他","2062 3557 6671 6754 6807 8464"),
    (3,"居家生活","其他","8482 9911 9924 9934 9935"),
    (3,"建材營造","紡織纖維","1439 1472"),
    (3,"建材營造","電腦及週邊設備業","2442"),
    (3,"通信網路業","電腦及週邊設備業","2424"),
    (3,"食品工業","半導體業","3054"),
)
LABELS={
    "綠能環保":"綠能環保類指數","數位雲端":"數位雲端類指數",
    "運動休閒":"運動休閒類指數","居家生活":"居家生活類指數",
    "建材營造":"建材營造類指數","紡織纖維":"紡織纖維類指數",
    "通信網路業":"通信網路類指數","食品工業":"食品類指數",
    "化學工業":"化學類指數","其他":"其他類指數","資訊服務業":"資訊服務類指數",
    "其他電子業":"其他電子類指數","貿易百貨":"貿易百貨類指數",
    "生技醫療業":"生技醫療類指數","觀光事業":"觀光類指數",
    "電腦及週邊設備業":"電腦及週邊設備類指數","半導體業":"半導體類指數",
}
FIRST_LISTED=set("6641 6768 8467 9802 6671 6807 8482".split())
INNOVATION={"6869","6873"}
EXPECTED={"綠能環保":12,"數位雲端":4,"運動休閒":15,"居家生活":11,
          "建材營造":3,"通信網路業":1,"食品工業":1}

def events():
    rows=[{"stock_id":sid,"old_category":old,"new_category":new,"source_page":page,
        "source_url":SOURCE_URL,"announcement_date":ANNOUNCED,"effective_date":EFFECTIVE,
        "listing_note":"INNOVATION_BOARD" if sid in INNOVATION else "FIRST_LISTING" if sid in FIRST_LISTED else None}
        for page,new,old,ids in GROUPS for sid in ids.split()]
    require(len(rows)==len({r["stock_id"] for r in rows})==47
        and Counter(r["new_category"] for r in rows)==EXPECTED
        and "1589" not in {r["stock_id"] for r in rows},"EVENT_PARITY")
    return sorted(rows,key=lambda x:x["stock_id"])

def gate(path):
    raw=p.read_bounded(path,80*1024*1024)
    require(p.sha(raw)==ARCHIVE_SHA,"V110F_ARCHIVE_SHA")
    r=f.b.decode(raw)
    require(r["status"]=="V110F_SECTOR_FACTOR_ARCHIVE_RESEARCH_COMPLETE"
        and r["coverage_report_sha256"]==f.FINAL_SHA
        and r["reference_sessions"]==r["matched_dates"]==1216
        and r["sector_candidate_rows"]==len(r["rows"])==38580
        and r["ranked_rows"]==33404 and r["ranked_dates"]==1096
        and r["rank_change_rows"]==32969 and r["latest_rank_date"]=="2026-11-27"
        and r["historical_availability_verified"] is False and r["historical_sector_membership_verified"] is False
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","ARCHIVE_GATE")
    return r

def link(rows):
    lookup={};dates=set()
    for r in rows:
        day,label=r["date"],r["sector_label"]
        dates.add(day)
        if day not in (BEFORE,EFFECTIVE):continue
        key=(day,label)
        require(key not in lookup and r["market"]=="twse" and r["model_admitted"] is False
            and r["historical_available_at"] is None and r["historical_sector_membership_verified"] is False,
            "FACTOR_SCOPE")
        lookup[key]=r
    ordered=sorted(dates)
    require(BEFORE in dates and EFFECTIVE in dates and ordered[ordered.index(EFFECTIVE)-1]==BEFORE,"EVENT_SESSIONS")
    out=[]
    for ev in events():
        for day,category,side in ((BEFORE,ev["old_category"],"PRE_EFFECTIVE"),
                                  (EFFECTIVE,ev["new_category"],"EFFECTIVE")):
            label=LABELS[category]
            z=lookup.get((day,label))
            require(z is not None,"INDEX_ROW_MISSING")
            require(z["sector_label"]==label and z["date"]==day,"INDEX_KEY")
            out.append({**ev,"date":day,"side":side,"announced_category":category,
                "sector_label_candidate":label,"index_source_sha256":z["source_sha256"],
                "contiguous_sessions":z["contiguous_sessions"],"windows":z["windows"],
                "rank_score":z["equal_weight_rank_score"],"state":z["state"],
                "historical_available_at":None,"historical_membership_verified":False,
                "stock_tradability_verified":False,"current_eligible_roster_verified":False,
                "model_admitted":False})
    return out

def run(root,archive):
    root,archive=map(lambda x:Path(x).absolute(),(root,archive))
    require(root==archive.parent and not p._is_reparse(archive)
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
            for x in (root,*root.parents)),"PRIVATE_SCOPE")
    r=gate(archive);rows=link(r["rows"])
    require(len(rows)==94,"LINK_COUNT")
    return {"status":"V110G_SECTOR_EVENT_PILOT_RESEARCH_COMPLETE",
        "archive_sha256":ARCHIVE_SHA,"source_url":SOURCE_URL,"announcement_date":ANNOUNCED,
        "effective_date":EFFECTIVE,"previous_session":BEFORE,"source_document_pages":3,
        "source_manually_transcribed":True,"source_document_bytes_locally_verified":False,
        "announcement_time_verified":False,"event_count":47,"link_candidate_rows":len(rows),
        "new_category_counts":EXPECTED,"innovation_board_event_count":len(INNOVATION),
        "ranked_candidate_rows":sum(x["rank_score"] is not None for x in rows),
        "unranked_candidate_rows":sum(x["rank_score"] is None for x in rows),
        "by_side":{s:{"rows":sum(x["side"]==s for x in rows),
            "ranked":sum(x["side"]==s and x["rank_score"] is not None for x in rows)}
            for s in ("PRE_EFFECTIVE","EFFECTIVE")},
        "historical_sector_membership_verified":False,"historical_availability_verified":False,
        "current_eligible_roster_verified":False,"full_history_membership_verified":False,
        "no_forward_or_backward_fill":True,"no_index_constituent_inference":True,
        "tpex_sector_history_verified":False,"price_index_not_total_return":True,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED","rows":rows}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","archive","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.archive)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
