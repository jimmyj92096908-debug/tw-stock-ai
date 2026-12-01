"""Read quote display fields from the authenticated Dec 1 archive receipts only."""
import json
import math
from scripts.v51_daily_increment_research import quote_jobs,parse_price,signal_bar
from scripts.v51_next_session_technical import replay_saved
from scripts.v51_tpex_daily_quotes_bridge import select_table

TWSE_FIELDS=("證券代號","證券名稱","成交股數","成交筆數","成交金額","開盤價",
             "最高價","最低價","收盤價","漲跌(+/-)","漲跌價差")

def names(table,code_field,name_field,keys):
    fields=table["fields"]
    if fields.count(code_field)!=1 or fields.count(name_field)!=1:
        raise ValueError("QUOTE_NAME_FIELDS")
    i,j=fields.index(code_field),fields.index(name_field)
    out={}
    for row in table["data"]:
        if not isinstance(row,list) or len(row)<=max(i,j):
            continue
        s=str(row[i]).strip()
        if s not in keys:
            continue
        v=row[j]
        if (s in out or not isinstance(v,str) or not 0<len(v.strip())<=80
            or any(ord(c)<32 or ord(c)==127 for c in v.strip())):
            raise ValueError("QUOTE_NAME_ROW")
        out[s]=v.strip()
    if set(out)!=set(keys):
        raise ValueError("QUOTE_NAME_COHORT")
    return out

def read_quotes(folder,receipts,signal,details):
    plan=[(m,k,u,p) for m,k,u,p in quote_jobs(signal=signal) if k in ("quote","regular","full")]
    selected=[r for r in receipts if r.get("kind") in ("quote","regular","full")]
    if [(r["market"],r["kind"]) for r in selected]!=[(m,k) for m,k,u,p in plan]:
        raise ValueError("QUOTE_DISPLAY_RECEIPTS")
    prices={}
    labels={}
    for (m,k,url,params),r in zip(plan,selected):
        if r.get("date")!=signal or r.get("status")!="PARSED_DATED_QUOTE":
            raise ValueError("QUOTE_DISPLAY_DATE")
        raw,_=replay_saved(folder,r,url,params)
        bars=parse_price(m,k,raw,signal=signal)
        if len(bars)!=r.get("rows"):
            raise ValueError("QUOTE_DISPLAY_COUNT")
        prices[m,k]=bars
        keys={s for s,v in details.items() if v["market"]==m}
        if m=="twse":
            obj=json.loads(raw.decode("utf-8-sig"))
            tables=[t for t in obj["tables"] if all(f in t.get("fields",[]) for f in TWSE_FIELDS)]
            if len(tables)!=1:
                raise ValueError("QUOTE_NAME_TABLE")
            labels.update(names(tables[0],"證券代號","證券名稱",keys))
        elif k=="full":
            t=select_table(raw,signal,allowed_dates=(signal,))
            # The admitted table schema has plain code/name labels.
            from src.tpex_dated_bulk_canary import clean_field
            labels.update(names({**t,"fields":[clean_field(f) for f in t["fields"]]},"代號","名稱",keys))
    return prices,labels

def bind(details,prices,labels):
    if set(labels)!=set(details):
        raise ValueError("QUOTE_DISPLAY_COHORT")
    result={}
    for s,r in details.items():
        m=r["market"]
        key=m,s
        bar=prices["twse","quote"].get(key) if m=="twse" else signal_bar(prices["tpex","full"].get(key),prices["tpex","regular"].get(key))
        if bar is None:
            raise ValueError("QUOTE_DISPLAY_BAR")
        o,h,l,c=map(float,(bar["open"],bar["high"],bar["low"],bar["close"]))
        v=bar["volume"]
        if (not all(math.isfinite(x) for x in (o,h,l,c)) or not 0<l<=min(o,c)<=max(o,c)<=h
            or o!=r["raw_open"] or c!=r["raw_close"] or type(v) is not int or v!=r["bars"][-1][5]):
            raise ValueError("QUOTE_DISPLAY_PARITY")
        result[s]={"quote_name":labels[s],"raw_high":h,"raw_low":l,"quote_volume":v}
    return result

def enrich(details,folder,receipts,signal):
    prices,labels=read_quotes(folder,receipts,signal,details)
    extra=bind(details,prices,labels)
    for s,fields in extra.items():
        details[s].update(fields)
