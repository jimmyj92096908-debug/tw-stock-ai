"""Replay the two owner-observed Dec 1 valuation receipts; display only."""
from collections import Counter
from decimal import Decimal,InvalidOperation
from html import escape
import json
from pathlib import Path
import re
from scripts.v51_valuation_probe import JOBS,inspect,SIGNAL
from scripts.v51_next_session_technical import replay_saved
from scripts.v51_next_lagged_chip import read_bounded
from scripts.v51_full_scope_technical import _is_reparse

REPORT="v51-valuation-probe-20261201.json"
PINS={
 "twse":("0fe6c2b8212c8594958a4e487f4791f350971279f11685e7f7752dd9183516b0",66585,"2026-12-01T09:45:08.853525+00:00",1088),
 "tpex":("65878e44e9889dd82b978ea934dc5a6f05a2a8f3547c1cdc61b8224e3fe52c7a",70825,"2026-12-01T09:45:29.151486+00:00",897)}
FIELDS={
 "twse":["證券代號","證券名稱","收盤價","殖利率(%)","股利年度","本益比","股價淨值比","財報年/季"],
 "tpex":["股票代號","公司名稱","本益比","每股股利","股利年度","殖利率(%)","股價淨值比","財報年/季"]}
MISSING={"","-","--","---","N/A","NA","不適用","無"}
NUMBER=re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")
def number(v,*,positive=False):
    if type(v) not in (str,int,float):
        return None
    s=str(v).strip()
    if s in MISSING or len(s)>50 or NUMBER.fullmatch(s) is None:
        return None
    try:
        x=Decimal(s.replace(",",""))
    except InvalidOperation:
        return None
    if not x.is_finite() or abs(x)>Decimal("1e12") or x<0 or (positive and x==0):
        return None
    return x

def text_field(v):
    if type(v) not in (str,int):
        return None
    s=str(v).strip()
    if s in MISSING or not 0<len(s)<=40 or any(ord(c)<32 or ord(c)==127 for c in s):
        return None
    return s

def parse(m,raw,expected_rows):
    obj=json.loads(raw.decode("utf-8-sig"))
    if obj.get("date")!="20261201":
        raise ValueError("VALUATION_DATE")
    if m=="twse":
        if obj.get("stat")!="OK" or obj.get("total")!=expected_rows or obj.get("title")!="115年12月01日 個股日本益比、殖利率及股價淨值比":
            raise ValueError("VALUATION_TWSE_SCHEMA")
        table=obj
    elif m=="tpex":
        ts=obj.get("tables")
        if obj.get("stat")!="ok" or not isinstance(ts,list) or len(ts)!=1 or ts[0].get("date")!="115/12/01":
            raise ValueError("VALUATION_TPEX_SCHEMA")
        table=ts[0]
    else:
        raise ValueError("VALUATION_MARKET")
    if table.get("fields")!=FIELDS[m] or not isinstance(table.get("data"),list) or len(table["data"])!=expected_rows:
        raise ValueError("VALUATION_FIELDS")
    result={}
    seen=set()
    for row in table["data"]:
        if not isinstance(row,list) or len(row)!=8:
            raise ValueError("VALUATION_ROW_WIDTH")
        s=str(row[0]).strip()
        if not re.fullmatch(r"[0-9]{4}",s):
            continue
        if s in seen:
            raise ValueError("VALUATION_DUPLICATE")
        seen.add(s)
        if s in ("1589","1808"):
            continue
        name=text_field(row[1])
        if name is None:
            continue
        if m=="twse":
            close,yield_pct,year,pe,pb,period=row[2:]
            dividend=None
        else:
            pe,dividend,year,yield_pct,pb,period=row[2:]
            close=None
        result[s]={"name":name,"close":number(close,positive=True),"pe":number(pe,positive=True),
                   "pb":number(pb,positive=True),"yield_pct":number(yield_pct),
                   "dividend":number(dividend),"year":text_field(year),"period":text_field(period)}
    return result

def saved(root,signal):
    if signal!=SIGNAL:
        raise ValueError("VALUATION_SIGNAL")
    root=Path(root)
    path=root/REPORT
    folder=path.with_suffix("")
    if any(_is_reparse(p) for p in (root,*root.parents,path,folder)):
        raise ValueError("VALUATION_PATH")
    r=json.loads(read_bounded(path,65536))
    if (r.get("status")!="VALUATION_SOURCE_PROBE_ONLY" or r.get("signal_date")!=signal
        or r.get("http_request_attempts")!=2 or r.get("valuation_rows_admitted")!=0
        or r.get("model_release")!="BLOCKED" or r.get("trade_authorized") is not False):
        raise ValueError("VALUATION_REPORT")
    recs=r["receipts"]
    if [x.get("market") for x in recs]!=["twse","tpex"]:
        raise ValueError("VALUATION_RECEIPTS")
    out={}
    for (m,url,params),rec in zip(JOBS,recs):
        sha,size,stamp,n=PINS[m]
        if ((rec.get("raw_sha256"),rec.get("size"),rec.get("captured_at_utc"))!=(sha,size,stamp)
            or rec.get("date")!=signal or rec.get("kind")!="valuation" or rec.get("status")!="SOURCE_SHAPE_CAPTURED"):
            raise ValueError("VALUATION_RECEIPT_PIN")
        raw,_=replay_saved(folder,rec,url,params)
        shape=inspect(raw)
        if any(rec.get(k)!=v for k,v in shape.items()) or shape["date_status_and_minimum_rows_candidate"] is not True:
            raise ValueError("VALUATION_SHAPE_DRIFT")
        out[m]=parse(m,raw,n)
    return out

def attach(data,markets):
    details=data["stock_details"]
    if set(markets)!={"twse","tpex"}:
        raise ValueError("VALUATION_MARKETS")
    c=Counter()
    by={}
    for s,r in details.items():
        m=r["market"]
        v=markets[m].get(s)
        if v is None:
            c["missing_source"]+=1
            continue
        name=r.get("quote_name")
        if name is not None and "".join(name.split())!="".join(v["name"].split()):
            c["name_mismatch"]+=1
            continue
        if m=="twse" and v["close"]!=Decimal(str(r["raw_close"])):
            c["close_mismatch"]+=1
            continue
        c["matched"]+=1
        c[m]+=1
        c["name_verified"]+=int(name is not None)
        c["close_verified"]+=int(m=="twse")
        for k in ("pe","pb","yield_pct","dividend"):
            c[k]+=int(v[k] is not None)
        c["all_three"]+=int(all(v[k] is not None for k in ("pe","pb","yield_pct")))
        by[s]={**v,"market":m,"name_verified":name is not None,
               "earnings_yield_pct":Decimal(100)/v["pe"] if v["pe"] is not None else None}
    for s,r in details.items():
        r["valuation"]=by.get(s)
    data["valuation_coverage"]={k:c[k] for k in ("matched","twse","tpex","pe","pb","yield_pct","dividend","all_three","name_verified","close_verified","missing_source","name_mismatch","close_mismatch")}
    data["valuation_coverage"].update(cohort=len(details),http_request_attempts=0,database_writes=0,model_features_added=0)

def attach_saved(root,data):
    attach(data,saved(root,data["signal_date"]))

def render_valuation(v,signal):
    out=["<h2>官方日估值</h2>"]
    if v is None:
        return out[0]+"<p>未介接或無符合來源核對條件的估值。</p>"
    out.append("<p>報表日期："+escape(signal)+"；盤後取得，僅供研究顯示，不納入當日封存模型。盈餘殖利率為 100／正本益比。缺值不補零。</p>")
    out.append("<p>"+("上市收盤價已交叉核對。" if v["market"]=="twse" else "上櫃估值報表未提供收盤價，未做估值報表價格交叉核對。")+(" 股票名稱已核對。" if v["name_verified"] else " 僅按市場及股票代號配對。")+"</p><div class=\"grid\">")
    for k,label in (("pe","本益比 PE（倍）"),("pb","股價淨值比 PB（倍）"),("yield_pct","官方殖利率（%）"),("earnings_yield_pct","盈餘殖利率（%）"),("dividend","官方每股股利（元）")):
        x=v[k]
        out.append('<div class="tile">'+label+'<span class="value">'+("—" if x is None else format(x,",.2f"))+'</span></div>')
    out.append("</div><p>股利年度（原報表）："+escape(v["year"] or "—")+"；財報年／季（原報表）："+escape(v["period"] or "—")+"。非未來股利或報酬保證。</p>")
    return "".join(out)
