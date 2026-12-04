"""V111B: official TPEx classification-event evidence and exact-date research links.

No interpolation, no backfill of current classifications, no inferred membership.
"""
import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
import unicodedata
from datetime import datetime, timezone
import requests
from scripts import v111_dual_sector_factor_catalog as a

p=a.p
require=a.require
CATALOG_SHA="cd6efd0a26dd86de6d3671f208f38a236c01226fe40e3755ed5eb5386eead77b"
MAX_HTML=2*1024*1024
SOURCES={
    "11202011201":("https://www.tpex.org.tw/storage/eb_data/11205/11202011201.html","2023-05-23","2023-07-03"),
    "11502011171":("https://www.tpex.org.tw/storage/eb_data/11505/11502011171.html","2026-05-19","2026-06-01"),
}
NEW_2023={
    "數位雲端":"3085 3687 5278 5287 5321 6741 6763 8044 8472 8477 2640 6690 6811",
    "居家生活":"2916 2924 2937 2947 3171 5902 5903 5904 6195 6728 8066 8433 8941 4609 4702 6616 6629",
    "綠能環保":"3073 3551 3713 5205 6624 6803 8087 8171 8390 8423 8440 8476",
    "運動休閒":"1593 6804 8420 8924 8928 8933 8938 9960",
    "觀光餐旅":"4530 5905","建材營造":"2718","半導體":"3178","資訊服務業":"6123","其他":"4154",
}
CHANGES_2026=(
    ("1595","電子零組件業","半導體業"),("2230","電機機械","居家生活"),
    ("3067","其他電子業","居家生活"),("3131","其他電子業","半導體業"),
    ("3313","其他","建材營造"),("4905","通信網路業","生技醫療"),
    ("4924","電腦及週邊設備業","綠能環保"),("5381","電子零組件業","電機機械"),
    ("6125","光電業","電機機械"),("6163","通信網路業","資訊服務業"),
    ("6236","其他","數位雲端"),("7718","鋼鐵工業","電機機械"),("8932","其他","數位雲端"),
)
LABELS={
    "數位雲端":"數位雲端類","居家生活":"居家生活類","綠能環保":"綠能環保類",
    "運動休閒":None,"觀光餐旅":"觀光餐旅類","建材營造":"建材營造類",
    "半導體":"半導體業","半導體業":"半導體業","資訊服務業":"資訊服務業",
    "其他":"其他類","電子零組件業":"電子零組件業","電機機械":"電機機械類",
    "其他電子業":"其他電子類","通信網路業":"通信網路業","生技醫療":"生技醫療類",
    "電腦及週邊設備業":"電腦及週邊設備業","光電業":"光電業","鋼鐵工業":"鋼鐵類",
}

class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.hidden+=1
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.hidden:self.hidden-=1
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)

def document_text(raw,number):
    require(0<len(raw)<=MAX_HTML,"HTML_SIZE")
    for encoding in ("utf-8-sig","cp950","big5"):
        try:html=raw.decode(encoding)
        except UnicodeDecodeError:continue
        parser=VisibleText();parser.feed(html);parser.close()
        text=re.sub(r"\s+","",unicodedata.normalize("NFKC","".join(parser.parts)))
        if "證券櫃檯買賣中心" in text and number in text:return text
    raise ValueError("HTML_IDENTITY_OR_ENCODING")

def events_from_text(number,text):
    url,ann,effective=SOURCES[number]
    roc=lambda d:f"{int(d[:4])-1911}年{int(d[5:7])}月{int(d[8:])}日"
    require(roc(ann) in text and roc(effective) in text,"ANNOUNCEMENT_DATES")
    if number=="11202011201":
        start="二、本次計有56家上櫃公司調整產業類別"
        end="三、本次計有30家興櫃公司"
        require(text.count(start)==text.count(end)==1,"MARKET_SECTION")
        section=text.split(start,1)[1].split(end,1)[0]
        require(end in text.split(start,1)[1],"SECTION_ORDER")
        before,sep,after=section.partition("其他調整產業類別情形")
        require(bool(sep),"OTHER_SECTION")
        groups={}
        for hit in re.finditer(r"([1-4])、(數位雲端|居家生活|綠能環保|運動休閒):(.+?)(?=共計\d+家)",before):
            key=hit.group(2)
            require(key not in groups,"GROUP_DUPLICATE")
            groups[key]=re.findall(r"\((\d{4})\)",hit.group(3))
        for hit in re.finditer(r"調整至「([^」]+)」([^;。]+)",after):
            key=hit.group(1)
            require(key not in groups,"GROUP_DUPLICATE")
            groups[key]=re.findall(r"\((\d{4})\)",hit.group(2))
        require(set(groups)==set(NEW_2023) and all(sorted(ids)==sorted(NEW_2023[k].split())
            for k,ids in groups.items()),"2023_GROUP_PARITY")
        records=[(sid,None,k) for k,ids in groups.items() for sid in ids]
        require(len(records)==len(set(re.findall(r"\((\d{4})\)",section)))==56,"2023_ROSTER")
    else:
        records=re.findall(r"股票代號:(\d{4})\)由「([^」]+)」調整為「([^」]+)」",text)
        require(sorted(records)==sorted(CHANGES_2026),"2026_CHANGE_PARITY")
    require(len(records)==len({x[0] for x in records}) and all(x[0]!="1589" for x in records),"STOCK_ROSTER")
    return [{"market":"tpex","stock_id":sid,"old_category":old,"new_category":new,
        "announcement_date":ann,"effective_date":effective,"announcement_number":number,"source_url":url}
        for sid,old,new in sorted(records)]

def fetch(number):
    url=SOURCES[number][0]
    with requests.Session() as session:
        session.trust_env=False
        with session.get(url,headers={"User-Agent":"TwStockAI research classification source check","Accept":"text/html"},
                timeout=(12,40),allow_redirects=False,verify=True,stream=True) as response:
            require(response.status_code==200 and response.url==url,"HTTP_"+str(response.status_code))
            blocks=[];size=0
            for block in response.iter_content(65536):
                size+=len(block);require(size<=MAX_HTML,"RESPONSE_CAP");blocks.append(block)
            require(size>0,"EMPTY_RESPONSE")
            return b"".join(blocks)

def load_sources(store,limit,fetcher=fetch,pause=time.sleep):
    require(type(limit) is int and 0<=limit<=2,"REQUEST_LIMIT")
    require(store.is_dir() and not p._is_reparse(store),"STORE_SCOPE")
    require(all(f.name in SOURCES and f.is_dir() and not p._is_reparse(f) for f in store.iterdir()),"STORE_CONTENTS")
    events=[];receipts=[];attempts=0
    for number,(url,_,_) in SOURCES.items():
        folder=store/number
        if not folder.exists():
            require(attempts<limit,"SOURCE_NOT_SAVED:"+number)
            if attempts:pause(5)
            attempts+=1
            raw=fetcher(number)
            require(isinstance(raw,bytes) and 0<len(raw)<=MAX_HTML,"RESPONSE_CAP")
            # Parse and compare against manually reviewed announcement identifiers before saving.
            events_from_text(number,document_text(raw,number))
            folder.mkdir(exist_ok=False)
            with (folder/"source.html").open("xb") as f:f.write(raw)
            p.write_json(folder/"receipt.json",{"announcement_number":number,"url":url,
                "bytes":len(raw),"sha256":p.sha(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()})
        require(not p._is_reparse(folder) and {f.name for f in folder.iterdir()}=={"source.html","receipt.json"}
            and all(f.is_file() and not p._is_reparse(f) for f in folder.iterdir()),"SOURCE_SCOPE")
        raw=p.read_bounded(folder/"source.html",MAX_HTML)
        rec=a.o.a.decode(p.read_bounded(folder/"receipt.json",65536))
        require(set(rec)=={"announcement_number","url","bytes","sha256","captured_at_utc"}
            and rec["announcement_number"]==number and rec["url"]==url
            and rec["bytes"]==len(raw) and rec["sha256"]==p.sha(raw),"RECEIPT_PARITY")
        require(datetime.fromisoformat(rec["captured_at_utc"]).utcoffset().total_seconds()==0,"RECEIPT_UTC")
        records=events_from_text(number,document_text(raw,number))
        events.extend({**e,"announcement_sha256":rec["sha256"]} for e in records)
        receipts.append(rec)
    return events,receipts,attempts

def gate(path):
    r=a.pinned(path,CATALOG_SHA,128*1024*1024)
    require(r["status"]=="V111A_DUAL_SECTOR_CATALOG_RESEARCH_COMPLETE"
        and r["twse_archive_sha256"]==a.g.ARCHIVE_SHA and r["tpex_relative_sha256"]==a.RELATIVE_SHA
        and r["reference_sessions"]==1216 and r["factor_rows"]==len(r["rows"])==64199
        and r["market_rows"]=={"twse":38580,"tpex":25619}
        and r["event_candidate_rows"]==len(r["event_links"])==94
        and r["model_release"]=="BLOCKED"
        and all(type(r[k]) is int and r[k]==0 for k in a.n.ZERO_FIELDS)
        and all(r[k] is False for k in ("full_stock_membership_verified","historical_availability_verified",
            "historical_sector_membership_verified","current_eligible_roster_verified","trade_authorized")),
        "CATALOG_GATE")
    return r

def link(events,rows):
    lookup={};cal=set()
    for r in rows:
        if r["market"]!="tpex":continue
        day,label=r["date"],r["sector_label"];key=(day,label)
        require(key not in lookup and r["model_admitted"] is False
            and r["historical_available_at"] is None,"FACTOR_SCOPE")
        lookup[key]=r;cal.add(day)
    cal=sorted(cal);out=[];seen=set()
    for e in events:
        require(e["market"]=="tpex" and e["stock_id"]!="1589" and e["announcement_date"]<e["effective_date"],"EVENT_SCOPE")
        require(e["effective_date"] in cal and cal.index(e["effective_date"])>0,"EFFECTIVE_SESSION")
        previous=cal[cal.index(e["effective_date"])-1]
        cases=[(e["effective_date"],e["new_category"],"EFFECTIVE")]
        if e["old_category"] is not None:cases.insert(0,(previous,e["old_category"],"PRE_EFFECTIVE"))
        for day,category,side in cases:
            require(category in LABELS and e["announcement_date"]<=day,"CATEGORY_OR_DATE")
            key=(e["stock_id"],day)
            require(key not in seen,"EVENT_DUPLICATE");seen.add(key)
            label=LABELS[category];r=lookup.get((day,label))
            if label is not None:require(r is not None,"MISSING_INDEX_ROW")
            out.append({**e,"date":day,"side":side,"announced_category":category,
                "sector_label_candidate":label,"link_status":"NO_ARCHIVED_INDEX" if r is None else "EXACT_DATE_INDEX_CANDIDATE",
                "index_source_sha256":None if r is None else r["source_sha256"],
                "common_price_rank_score":None if r is None else r["common_price_rank_score"],
                "windows":None if r is None else r["windows"],"historical_available_at":None,
                "historical_membership_verified":False,"stock_tradability_verified":False,
                "current_eligible_roster_verified":False,"model_admitted":False})
    return sorted(out,key=lambda r:(r["date"],r["stock_id"]))

def run(root,catalog,store,limit):
    root,catalog,store=map(lambda q:Path(q).absolute(),(root,catalog,store))
    require(root.is_dir() and not p._is_reparse(root) and catalog.parent==store.parent==root
        and store.name=="v111b-tpex-classification-source","PRIVATE_SCOPE")
    require(type(limit) is int and 0<=limit<=2,"REQUEST_LIMIT")
    # lstat rejects reparse points, including dangling links; absent path is valid only on first capture.
    try:
        store.lstat()
    except FileNotFoundError:
        require(limit>0,"SOURCE_STORE_NOT_SAVED")
        missing=True
    else:
        require(not p._is_reparse(store) and store.is_dir(),"STORE_SCOPE")
        missing=False
    prior=gate(catalog)
    if missing:store.mkdir(exist_ok=False)
    require(store.is_dir() and not p._is_reparse(store),"STORE_SCOPE")
    events,receipts,attempts=load_sources(store,limit)
    rows=link(events,prior["rows"])
    counts=Counter(r["link_status"] for r in rows)
    require(len(events)==69 and len(rows)==82 and counts=={"EXACT_DATE_INDEX_CANDIDATE":74,"NO_ARCHIVED_INDEX":8}
        and len({r["stock_id"] for r in events})==69,"EVENT_COUNTS")
    return {"status":"V111B_TPEX_EVENT_RESEARCH_COMPLETE","catalog_sha256":CATALOG_SHA,
        "source_documents":receipts,"source_document_content_replayed":True,
        "tpex_event_count":len(events),"tpex_candidate_rows":len(rows),"tpex_index_linked_rows":counts["EXACT_DATE_INDEX_CANDIDATE"],
        "tpex_no_index_rows":counts["NO_ARCHIVED_INDEX"],
        "tpex_ranked_candidates":sum(r["common_price_rank_score"] is not None for r in rows),
        "old_category_unknown_events":sum(e["old_category"] is None for e in events),
        "prior_twse_event_count":prior["event_stock_count"],"prior_twse_candidate_rows":prior["event_candidate_rows"],
        "no_forward_or_backward_fill":True,"no_current_classification_backfill":True,
        "historical_sector_membership_verified":False,"historical_availability_verified":False,
        "full_stock_membership_verified":False,"current_eligible_roster_verified":False,
        "source_origin_authenticated":False,"events":events,"rows":rows,
        **{k:0 for k in a.n.ZERO_FIELDS},"http_requests":attempts,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","catalog","store","output"):ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--limit",type=int,default=0)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.catalog,x.store,x.limit)
    p.write_json(x.output,r)
    print(json.dumps({**r,"events":len(r["events"]),"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
