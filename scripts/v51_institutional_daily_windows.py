"""Dual-market institutional arithmetic and strict 20-reference-session windows.

TPEx positional mapping is a research candidate checked by arithmetic, not
independent historical schema or publication proof. No missing-day imputation.
"""
import argparse
from collections import Counter,defaultdict,deque
import hashlib
import json
from pathlib import Path
from scripts.v51_institutional_cache_replay import run as replay,iso
from scripts.v51_institutional_row_audit import TWSE_FIELDS,CODE,integer,row_check
from scripts.v51_issuer_depth import load_frozen_calendar

TPEX_FIELDS=("代號","名稱")+("買進股數","賣出股數","買賣超股數")*7+("三大法人買賣超股數合計",)
TWSE_HASH="9e39fafb402fa8b7f3d775864fc4d63229ee0ecc0b86dc70b5bccf3ed6b48901"

def tpex_rows(obj,d):
    ts=obj.get("tables")
    if not isinstance(ts,list) or len(ts)!=2 or ts[1]!={} or not isinstance(ts[0],dict):
        raise ValueError("TPEX_TABLE_LAYOUT")
    t=ts[0]
    if iso(t.get("date"))!=d or tuple(t.get("fields",[]))!=TPEX_FIELDS or t.get("columnNum")!=25:
        raise ValueError("TPEX_HEADER")
    rows=t.get("data")
    if not isinstance(rows,list) or len(rows)>10000:
        raise ValueError("TPEX_ROWS")
    return rows

def tpex_check(r):
    if not isinstance(r,list) or len(r)!=24:
        return "ROW_WIDTH",None
    if not isinstance(r[0],str) or not CODE.fullmatch(r[0].strip()):
        return "NON_FOUR_DIGIT_SECURITY",None
    code=r[0].strip()
    if code in ("1589","1808"):
        return "EXCLUDED_SECURITY",None
    try:
        v=[integer(x) for x in r[2:]]
    except ValueError:
        return "NON_INTEGER",None
    g=[v[i:i+3] for i in range(0,21,3)]
    if any(min(b,s)<0 or b-s!=n for b,s,n in g):
        return "BUY_SELL_NET_MISMATCH",None
    if any(g[0][j]+g[1][j]!=g[2][j] for j in range(3)):
        return "FOREIGN_COMPONENT_MISMATCH",None
    if any(g[4][j]+g[5][j]!=g[6][j] for j in range(3)):
        return "DEALER_COMPONENT_MISMATCH",None
    if g[0][2]+g[3][2]+g[6][2]!=v[-1]:
        return "TOTAL_MISMATCH",None
    return "ARITHMETIC_MATCH",(code,g[0][2],g[3][2],g[6][2])

def update_hash(h,row):
    h.update(json.dumps(row,separators=(",",":"),ensure_ascii=True).encode()+b"\n")

class Windows:
    def __init__(self,calendar,*,on_window=None):
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.on_window=on_window
        self.counts=defaultdict(Counter)
        self.by_year=defaultdict(Counter)
        self.states={}
        self.days=defaultdict(set)
        self.window_days=defaultdict(set)
        self.row_hash={m:hashlib.sha256() for m in ("twse","tpex")}
        self.window_hash={m:hashlib.sha256() for m in ("twse","tpex")}
        self.last={}
    def consume(self,m,d,obj):
        c=self.counts[m]
        c["bound_bodies"]+=1
        if d not in self.index or not isinstance(obj,dict) or iso(obj.get("date"))!=d or obj.get("stat") not in ("OK","ok"):
            raise ValueError("BODY_DATE_STATUS")
        i=self.index[d]
        if i<=self.last.get(m,-1):
            raise ValueError("DATE_ORDER")
        self.last[m]=i
        if m=="twse":
            if tuple(obj.get("fields",[]))!=TWSE_FIELDS or not isinstance(obj.get("data"),list):
                raise ValueError("TWSE_HEADER")
            rows=obj["data"]
            check=row_check
        else:
            rows=tpex_rows(obj,d)
            check=tpex_check
        c["raw_rows"]+=len(rows)
        seen=Counter(r[0].strip() for r in rows if isinstance(r,list) and r and isinstance(r[0],str) and CODE.fullmatch(r[0].strip()))
        daily=[]
        for r in rows:
            status,v=check(r)
            if v is not None and seen[v[0]]!=1:
                status,v="DUPLICATE_SECURITY",None
            c[status]+=1
            if v is not None:
                daily.append(v)
        yr=self.by_year[m,d[:4]]
        if daily:
            self.days[m].add(d)
            yr["dates_with_arithmetic_rows"]+=1
            yr["arithmetic_rows"]+=len(daily)
        for code,f,t,b in sorted(daily):
            update_hash(self.row_hash[m],[m,d,code,f,t,b])
            k=m,code
            last,q=self.states.get(k,(-2,deque(maxlen=20)))
            if last!=i-1:
                q.clear()
            q.append((f,t,b))
            self.states[k]=(i,q)
            if len(q)==20:
                sums=[sum(row[j] for row in q) for j in range(3)]
                c["strict20_window_rows"]+=1
                yr["strict20_window_rows"]+=1
                self.window_days[m].add(d)
                update_hash(self.window_hash[m],[m,d,code,*sums])
                if self.on_window is not None:
                    self.on_window(m,code,d,tuple(sums))
    def report(self):
        out={}
        for m in ("twse","tpex"):
            c=self.counts[m]
            if sum(c[k] for k in ("ARITHMETIC_MATCH","NON_FOUR_DIGIT_SECURITY","EXCLUDED_SECURITY","ROW_WIDTH","NON_INTEGER","BUY_SELL_NET_MISMATCH","FOREIGN_COMPONENT_MISMATCH","DEALER_COMPONENT_MISMATCH","TOTAL_MISMATCH","TOTAL_ONLY_WITH_FOREIGN_DEALER","DUPLICATE_SECURITY"))!=c["raw_rows"]:
                raise ValueError("ROW_CONSERVATION")
            out[m]={"counts":dict(c),"dates_with_arithmetic_rows":len(self.days[m]),
                    "strict20_window_dates":len(self.window_days[m]),
                    "arithmetic_rows_sha256":self.row_hash[m].hexdigest(),
                    "strict20_windows_sha256":self.window_hash[m].hexdigest(),
                    "by_year":{y:{**self.by_year[m,y],"strict20_window_dates":sum(d.startswith(y) for d in self.window_days[m])}
                               for y in sorted({d[:4] for d in self.calendar})}}
        return out

def run(root,calendar,*,on_window=None):
    a=Windows(calendar,on_window=on_window)
    r=replay(root,calendar,on_bound=a.consume)
    result=a.report()
    if any(r["markets"][m]["hash_bound_dates"]!=919 for m in result):
        raise ValueError("BOUND_DATE_DRIFT")
    if (a.counts["twse"]["raw_rows"]!=1120461 or a.counts["twse"]["ARITHMETIC_MATCH"]!=932662
        or a.row_hash["twse"].hexdigest()!=TWSE_HASH or a.counts["tpex"]["raw_rows"]!=766170):
        raise ValueError("PINNED_ROW_DRIFT")
    common=a.days["twse"]&a.days["tpex"]
    strict=a.window_days["twse"]&a.window_days["tpex"]
    return {"status":"DAILY_INSTITUTIONAL_STRICT_WINDOWS_COMPLETE","markets":result,
            "common_arithmetic_dates":len(common),"common_strict20_window_dates":len(strict),
            "missing_reference_dates":len(set(calendar)-common),
            "no_missing_day_imputation":True,"twse_reference_not_independent_tpex_calendar":True,
            "four_digit_code_not_listing_proof":True,"tpex_positional_schema_research_only":True,
            "window_rows_not_yet_joined_to_prices":True,"historical_publication_time_verified":False,
            "approved_training_rows":0,"model_fit_runs":0,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,ensure_ascii=True,allow_nan=False))
