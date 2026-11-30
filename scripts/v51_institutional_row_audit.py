"""Daily institutional row arithmetic and TPEx table-level diagnostics, read only."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_institutional_cache_replay import run as replay,iso
from scripts.v51_issuer_depth import load_frozen_calendar

TWSE_FIELDS=("證券代號","證券名稱",
 "外陸資買進股數(不含外資自營商)","外陸資賣出股數(不含外資自營商)","外陸資買賣超股數(不含外資自營商)",
 "外資自營商買進股數","外資自營商賣出股數","外資自營商買賣超股數",
 "投信買進股數","投信賣出股數","投信買賣超股數","自營商買賣超股數",
 "自營商買進股數(自行買賣)","自營商賣出股數(自行買賣)","自營商買賣超股數(自行買賣)",
 "自營商買進股數(避險)","自營商賣出股數(避險)","自營商買賣超股數(避險)","三大法人買賣超股數")
INT=re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)")
CODE=re.compile(r"[0-9]{4}")

def integer(v):
    if type(v) is int:
        n=v
    elif isinstance(v,str) and INT.fullmatch(v.strip()):
        n=int(v.strip().replace(",",""))
    else:
        raise ValueError("INTEGER")
    if abs(n)>10**13:
        raise ValueError("INTEGER_RANGE")
    return n

def row_check(r):
    if not isinstance(r,list) or len(r)!=19:
        return "ROW_WIDTH",None
    if not isinstance(r[0],str) or not CODE.fullmatch(r[0].strip()):
        return "NON_FOUR_DIGIT_SECURITY",None
    code=r[0].strip()
    if code in ("1589","1808"):
        return "EXCLUDED_SECURITY",None
    try:
        v={i:integer(r[i]) for i in range(2,19)}
    except ValueError:
        return "NON_INTEGER",None
    for a,b,c in ((2,3,4),(5,6,7),(8,9,10),(12,13,14),(15,16,17)):
        if min(v[a],v[b])<0 or v[a]-v[b]!=v[c]:
            return "BUY_SELL_NET_MISMATCH",None
    if v[14]+v[17]!=v[11]:
        return "DEALER_COMPONENT_MISMATCH",None
    if v[4]+v[10]+v[11]!=v[18]:
        return ("TOTAL_ONLY_WITH_FOREIGN_DEALER" if v[4]+v[7]+v[10]+v[11]==v[18] else "TOTAL_MISMATCH"),None
    return "ARITHMETIC_MATCH",(code,v[4],v[10],v[11])

def header_shape(v):
    # Preserve actual column labels (not data values), including grouped headers.
    if v is None:
        return None
    if isinstance(v,str) and len(v)<=240:
        return v
    if isinstance(v,list) and len(v)<=100:
        return [header_shape(x) for x in v]
    if isinstance(v,dict) and len(v)<=20:
        return {k:header_shape(x) for k,x in sorted(v.items()) if k in ("title","name","label","text","field","children","columns","fields","rowspan","colspan","rowSpan","colSpan")}
    if type(v) is int:
        return v
    return {"type":type(v).__name__}

def table_shape(t):
    if not isinstance(t,dict):
        return {"type":type(t).__name__}
    data=t.get("data")
    fields=t.get("fields")
    return {"keys":sorted(t),"field_type":type(fields).__name__,
            "fields":header_shape(fields),"columnNum":header_shape(t.get("columnNum")),
            "data_type":type(data).__name__,
            "row_widths":dict(Counter(str(len(r)) if isinstance(r,list) else type(r).__name__ for r in data)) if isinstance(data,list) else {},
            "data_rows":len(data) if isinstance(data,list) else None}

class Audit:
    def __init__(self):
        self.counts=defaultdict(Counter)
        self.years=defaultdict(Counter)
        self.tpex_shapes={}
        self.sha=hashlib.sha256()
    def consume(self,m,d,obj):
        c=self.counts[m]
        c["bound_bodies"]+=1
        if not isinstance(obj,dict) or iso(obj.get("date"))!=d or obj.get("stat") not in ("OK","ok"):
            c["body_date_or_status_rejected"]+=1
            return
        if m=="tpex":
            tables=obj.get("tables")
            if not isinstance(tables,list) or not 1<=len(tables)<=8:
                c["invalid_tables"]+=1
                return
            c["body_date_status_match"]+=1
            for idx,t in enumerate(tables):
                shape=table_shape(t)
                n=shape.pop("data_rows",None)
                widths=shape.pop("row_widths",{})
                shape["table_index"]=idx
                shape["table_date_matches_if_present"]=isinstance(t,dict) and ("date" not in t or iso(t["date"])==d)
                key=json.dumps(shape,ensure_ascii=True,sort_keys=True,separators=(",",":"))
                a=self.tpex_shapes.setdefault(key,{"shape":shape,"tables":0,"rows":0,"row_widths":Counter(),"first_date":d,"last_date":d})
                a["tables"]+=1;a["rows"]+=n or 0;a["row_widths"].update(widths);a["last_date"]=d
                if len(self.tpex_shapes)>64:
                    raise ValueError("HEADER_VARIANT_LIMIT")
            return
        if tuple(obj.get("fields",[]))!=TWSE_FIELDS or not isinstance(obj.get("data"),list):
            c["header_rejected"]+=1
            return
        rows=obj["data"]
        c["raw_rows"]+=len(rows)
        seen=Counter(r[0].strip() for r in rows if isinstance(r,list) and r and isinstance(r[0],str) and CODE.fullmatch(r[0].strip()))
        daily=[]
        for r in rows:
            status,v=row_check(r)
            if v is not None and seen[v[0]]!=1:
                status,v="DUPLICATE_SECURITY",None
            c[status]+=1
            if v is not None:
                daily.append(v)
        if daily:
            c["dates_with_arithmetic_rows"]+=1
            self.years[d[:4]]["dates_with_arithmetic_rows"]+=1
            self.years[d[:4]]["arithmetic_rows"]+=len(daily)
            for v in sorted(daily):
                self.sha.update(json.dumps([m,d,*v],separators=(",",":"),ensure_ascii=True).encode()+b"\n")

def run(root,calendar):
    a=Audit()
    r=replay(root,calendar,on_bound=a.consume)
    if any(r["markets"][m]["hash_bound_dates"]!=919 or a.counts[m]["bound_bodies"]!=919 for m in ("twse","tpex")):
        raise ValueError("PINNED_BOUND_DATE_COUNTS")
    if a.counts["twse"]["raw_rows"]!=1120461:
        raise ValueError("TWSE_RAW_ROW_DRIFT")
    return {"status":"DAILY_INSTITUTIONAL_ROW_AUDIT_COMPLETE",
            "twse_counts":dict(a.counts["twse"]),"twse_by_year":dict(a.years),
            "twse_arithmetic_rows_sha256":a.sha.hexdigest(),
            "tpex_counts":dict(a.counts["tpex"]),"tpex_table_shapes":list(a.tpex_shapes.values()),
            "four_digit_code_not_listing_proof":True,"tpex_numeric_parser_not_yet_approved":True,
            "receipt_endpoint_binding_not_independently_verified":True,
            "historical_publication_time_verified":False,"approved_training_rows":0,
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,ensure_ascii=True,allow_nan=False))
