"""Bounded official TWSE price-sector index source pilot, research only.

Do not infer historical stock memberships from current classifications.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import shutil
import time
import requests
from scripts import v109_dual_market_research as e

p=e.p
require=p.require
decode=e.d.decode
PARENT_SHA="dd3d3a96298253a14d23a62877c01ef1251470f80307367896b91c9e3ef04d3a"
URL="https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
MAX_RAW=4*1024**2
PRIOR_SHA="fdba3261aa662198b2c5a646b30e8353779813b8167933b7a0a73fa9ace4e4cc"
FIRST_SHA="d5843f2aeb60134e66f3a0e2b604ac6dcedea56b3130581c20beecf500ad90b4"
SECTORS=("水泥","食品","塑膠","紡織纖維","電機機械","電器電纜","化學生技醫療","化學","生技醫療",
    "玻璃陶瓷","造紙","鋼鐵","橡膠","汽車","電子","半導體","電腦及週邊設備","光電","通信網路",
    "電子零組件","電子通路","資訊服務","其他電子","建材營造","航運","觀光","觀光餐旅",
    "金融保險","貿易百貨","油電燃氣","綠能環保","數位雲端","運動休閒","居家生活","其他")
LABELS={s+suffix for s in SECTORS for suffix in ("類指數","類股指數")}
BENCHMARK="發行量加權股價指數"

def gate(path):
    raw=p.read_bounded(path,e.c.MAX);require(p.sha(raw)==PARENT_SHA,"V109E_PARENT_SHA")
    x=decode(raw)
    require(x["status"]=="V109E_DUAL_MARKET_RESEARCH_COMPLETE"
        and x["parent_report_sha256"]==e.PARENT_SHA and x["taiex_report_sha256"]==e.d.PARENT_SHA
        and x["breadth_report_sha256"]==e.c.PARENT_SHA and x["calendar_sha256"]==e.b.a.e.d.a.h.g.f.EXPECTED_HASH
        and x["reference_sessions"]==x["dual_market_sessions"]==1216 and len(x["rows"])==1216
        and x["index_market_session_rows"]==2432 and x["tpex_receipts_replayed"]==61 and x["taiex_receipts_replayed"]==62
        and x["approved_training_rows"]==x["approved_total_return_rows"]==x["model_fit_runs"]==x["http_requests"]==0
        and x["production_neon_writes"]==x["line_messages_sent"]==0 and x["trade_authorized"] is False
        and x["model_release"]=="BLOCKED","PARENT_GATE")
    return x

def plan(cal):
    require(len(cal)==1216 and list(cal)==sorted(set(cal)),"CALENDAR")
    return [cal[0],cal[len(cal)//2],cal[-1]]

def params(day):
    return {"date":day.replace("-",""),"type":"IND","response":"json"}

def fetch(day):
    with requests.get(URL,params=params(day),headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
            timeout=(15,45),stream=True,allow_redirects=False) as response:
        require(response.status_code==200,"HTTP_STATUS")
        data=bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk);require(len(data)<=MAX_RAW,"RESPONSE_CAP")
    require(bool(data),"EMPTY_BODY")
    return bytes(data)

def parse(raw,day,benchmark):
    x=decode(raw)
    require(isinstance(x,dict) and x.get("stat")=="OK","SOURCE_STATUS")
    require(x.get("date")==day.replace("-",""),"RESPONSE_DATE")
    tables=x.get("tables")
    require(isinstance(tables,list) and 1<=len(tables)<=40 and all(isinstance(t,dict) for t in tables),"TABLES")
    date=datetime.fromisoformat(day)
    base_title="價格指數(臺灣證券交易所)"
    dated_title=f"{date.year-1911}年{date.month:02d}月{date.day:02d}日 "+base_title
    candidates=[t for t in tables if t.get("title") in (base_title,dated_title)]
    require(len(candidates)==1,"PRICE_TABLE")
    t=candidates[0];fields=t.get("fields");rows=t.get("data")
    require(isinstance(fields,list) and all(isinstance(f,str) for f in fields) and len(set(fields))==len(fields)
        and isinstance(rows,list) and 1<=len(rows)<=300,"SCHEMA")
    names=[f for f in ("指數","指數名稱") if f in fields]
    closes=[f for f in ("收盤指數","收市指數") if f in fields]
    require(len(names)==len(closes)==1,"INDEX_FIELDS")
    prices={};ignored=[]
    for row in rows:
        require(isinstance(row,list) and len(row)==len(fields),"ROW_WIDTH")
        z=dict(zip(fields,row));name=z[names[0]]
        require(isinstance(name,str) and name.strip(),"INDEX_NAME")
        name=name.strip()
        if name not in LABELS and name!=BENCHMARK:
            ignored.append(name);continue
        require(name not in prices,"DUPLICATE_INDEX")
        value=e.c.numeric(z[closes[0]])
        require(value>0,"INDEX_VALUE");prices[name]=value
    require(prices.get(BENCHMARK)==benchmark,"TAIEX_CLOSE_PARITY")
    prices.pop(BENCHMARK)
    require(len(prices)>=10,"SECTOR_COUNT")
    return {"status":"PRICE_SECTOR_CANDIDATES","source_rows":len(rows),"table_title":t["title"],"fields":fields,
        "taiex_close_match":True,"sector_count":len(prices),
        "sector_closes":{k:format(v,"f") for k,v in sorted(prices.items())},"unclassified_index_labels":sorted(set(ignored)),
        "historical_available_at":None,"stock_membership_verified":False,"model_admitted":False}

def profile(raw,day,benchmark):
    try:return parse(raw,day,benchmark)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        result={"status":"SOURCE_REVIEW","error_type":type(exc).__name__,
            "error_code":str(exc) if re.fullmatch(r"[A-Z_]{1,80}",str(exc)) else "REVIEW_REQUIRED"}
        try:
            x=decode(raw)
            if isinstance(x,dict):
                result.update(source_stat=x.get("stat"),response_date=x.get("date"),top_keys=sorted(x))
                tables=x.get("tables")
                if isinstance(tables,list):
                    result["observed_tables"]=[{"title":t.get("title"),"fields":t.get("fields"),
                        "first_row":t["data"][0] if isinstance(t.get("data"),list) and t["data"] else None,
                        "source_rows":len(t["data"]) if isinstance(t.get("data"),list) else None}
                        for t in tables[:10] if isinstance(t,dict)]
        except (ValueError,KeyError,TypeError):pass
        return result

def replay_first(prior,dates):
    raw=p.read_bounded(prior/"report.json",p.MAX)
    require(p.sha(raw)==PRIOR_SHA,"PRIOR_REPORT_SHA")
    r=decode(raw)
    require(r["status"]=="V110A_SOURCE_REVIEW" and r["parent_report_sha256"]==PARENT_SHA
        and r["planned_dates"]==dates and r["http_request_attempts"]==1
        and r["matched_dates"]==r["sector_candidate_rows"]==0
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and len(r["results"])==1,"PRIOR_GATE")
    old=r["results"][0];day=dates[0]
    require(day=="2021-11-23" and old["date"]==day and old["status"]=="SOURCE_REVIEW"
        and old["error_code"]=="PRICE_TABLE" and old["sha256"]==FIRST_SHA
        and old["bytes"]==19759,"PRIOR_RESULT")
    receipt=decode(p.read_bounded(prior/(day+".receipt.json"),65536))
    require(receipt=={k:old[k] for k in ("date","source","params","captured_at_utc","bytes","sha256")}
        and receipt["source"]==URL and receipt["params"]==params(day),"PRIOR_RECEIPT")
    data=p.read_bounded(prior/(day+".raw.json"),MAX_RAW)
    require(len(data)==19759 and p.sha(data)==FIRST_SHA,"PRIOR_RAW_HASH")
    return data,receipt

def run(root,parent,supplement,out,*,prior=None,fetcher=fetch,pause=time.sleep):
    root,parent,supplement,out=map(lambda x:Path(x).absolute(),(root,parent,supplement,out))
    require(root==parent.parent==supplement.parent==out.parent and out.name.startswith("v110a-sector-pilot-")
        and not out.exists() and not out.is_symlink() and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=gate(parent);cal,src=e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([x["date"] for x in r["rows"]]==list(cal),"CALENDAR_PARITY")
    idx={x["date"]:e.c.numeric(x["taiex_metrics"]["close"]) for x in r["rows"]}
    dates=plan(cal);require(shutil.disk_usage(root).free>=1024**3+3*MAX_RAW,"FREE_DISK")
    first=None
    if prior is not None:
        prior=Path(prior).absolute()
        require(prior.parent==root and prior.is_dir() and not p._is_reparse(prior),"PRIOR_SCOPE")
        first=replay_first(prior,dates)
    out.mkdir(exist_ok=False);results=[];attempts=0;replayed=0
    for day in dates:
        if attempts:pause(5)
        rec={"date":day,"source":URL,"params":params(day)}
        try:
            if first is not None and day==dates[0]:
                raw,rec=first;replayed+=1
            else:
                attempts+=1
                raw=fetcher(day);require(isinstance(raw,bytes) and 0<len(raw)<=MAX_RAW,"RESPONSE_CAP")
                rec.update(captured_at_utc=datetime.now(timezone.utc).isoformat(),bytes=len(raw),sha256=p.sha(raw))
            with (out/(day+".raw.json")).open("xb") as f:f.write(raw)
            p.write_json(out/(day+".receipt.json"),rec)
            require(p.read_bounded(out/(day+".raw.json"),MAX_RAW)==raw,"READBACK")
            x=profile(raw,day,idx[day]);results.append({**rec,**x})
        except (ValueError,OSError,requests.RequestException) as exc:
            results.append({**rec,"status":"TRANSPORT_OR_STORAGE_REVIEW","error_type":type(exc).__name__});break
        print("V110A",day,x["status"],x.get("sector_count",0),flush=True)
        if x["status"]!="PRICE_SECTOR_CANDIDATES":break
    good=[x for x in results if x["status"]=="PRICE_SECTOR_CANDIDATES"]
    return {"status":"V110A_SECTOR_PILOT_COMPLETE" if len(good)==3 else "V110A_SOURCE_REVIEW",
        "parent_report_sha256":PARENT_SHA,"calendar_sha256":r["calendar_sha256"],"calendar_supplement_directory":src,
        "planned_dates":dates,"http_request_attempts":attempts,"replayed_dates":replayed,"matched_dates":len(good),
        "prior_report_sha256":PRIOR_SHA if prior is not None else None,
        "sector_candidate_rows":sum(x["sector_count"] for x in good),"results":results,
        "tpex_sector_history_verified":False,"historical_sector_membership_verified":False,
        "historical_availability_verified":False,"historical_roster_verified":False,
        "price_index_not_total_return":True,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--prior",type=Path)
    ap.add_argument("--retrieve",action="store_true",required=True);x=ap.parse_args()
    r=run(x.root,x.parent,x.supplement,x.output,prior=x.prior)
    p.write_json(x.output/"report.json",r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output/"report.json")
if __name__=="__main__":main()
