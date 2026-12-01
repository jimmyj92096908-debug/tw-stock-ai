"""Advance authenticated institutional queues by one supplied reference session."""
from collections import Counter,deque
from datetime import date,datetime,timezone
import re
import time
import numpy as np
import requests
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_institutional_gap_retrieve import URLS,fetch,inspect,decode
from scripts.v51_next_session_technical import capture,error_code
from scripts.v51_continuation_seed import unzip_record
from scripts.v51_daily_chip_research import normalize

MARKETS=("twse","tpex")

def queries(d):
    day=date.fromisoformat(d)
    if day.isoformat()!=d:
        raise ValueError("QUEUE_DATE")
    return {"twse":{"date":day.strftime("%Y%m%d"),"selectType":"ALLBUT0999","response":"json"},
            "tpex":{"type":"Daily","sect":"EW","id":"","response":"json",
                    "date":f"{day.year-1911}/{day.month:02d}/{day.day:02d}"}}

def advance_queue(sessions,d,queue,bodies,*,minimum=500):
    if (len(sessions)!=20 or sessions!=sorted(set(sessions)) or d<=sessions[-1]
        or set(bodies)!=set(MARKETS) or len(queue)>4000):
        raise ValueError("QUEUE_CALENDAR_OR_MARKETS")
    if any(date.fromisoformat(x).isoformat()!=x for x in sessions+[d]):
        raise ValueError("QUEUE_DATE")
    sums={}
    def save(m,s,day,v):
        if day!=d or (m,s) in sums:
            raise ValueError("QUEUE_WINDOW_IDENTITY")
        sums[m,s]=v
    w=Windows(sessions+[d],on_window=save)
    prev=None
    for row in queue:
        if not isinstance(row,list) or len(row)!=3:
            raise ValueError("QUEUE_ROW")
        m,s,q=row
        k=m,s
        if (m not in MARKETS or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s)
            or s in ("1589","1808") or (prev is not None and k<=prev)
            or not isinstance(q,list) or not 1<=len(q)<=20):
            raise ValueError("QUEUE_KEY")
        if any(not isinstance(v,list) or len(v)!=3 or any(type(x) is not int or abs(x)>10**13 for x in v) for v in q):
            raise ValueError("QUEUE_VALUES")
        w.states[k]=(19,deque(map(tuple,q),maxlen=20))
        prev=k
    for m in MARKETS:
        w.last[m]=19
        w.consume(m,d,bodies[m])
        c=w.counts[m]
        if (c["ARITHMETIC_MATCH"]<minimum or c["raw_rows"]!=sum(c[k] for k in
            ("ARITHMETIC_MATCH","NON_FOUR_DIGIT_SECURITY","EXCLUDED_SECURITY"))):
            raise ValueError("QUEUE_DAILY_ARITHMETIC")
    state=[[m,s,[list(v) for v in q]] for (m,s),(i,q) in sorted(w.states.items()) if i==20]
    if { (m,s):tuple(sum(v[j] for v in q) for j in range(3)) for m,s,q in state if len(q)==20 }!=sums:
        raise ValueError("QUEUE_SUM_PARITY")
    return state,sums,w.report()

def normalized_next(packed,sums,d):
    out=[]
    prev=None
    for p in packed:
        r=unzip_record(p)
        k=r["market"],r["stock_id"]
        if prev is not None and k<=prev:
            raise ValueError("QUEUE_SEED_ORDER")
        prev=k
        raw=r["raw20"]
        if len(raw)!=20 or raw[-1][0]!=d:
            raise ValueError("QUEUE_PRICE_DATE")
        if k in sums:
            z=normalize(np.asarray([v[1:] for v in raw],dtype=np.int64),19,sums[k])
            if z is not None:
                out.append([*k,list(z)])
    return out

def retrieve(dest,d,gate):
    bodies={}
    receipts=[]
    attempts=0
    for m,p in queries(d).items():
        # The preceding price/action request also needs spacing.
        time.sleep(20)
        rec={"market":m,"date":d}
        if not gate(datetime.now(timezone.utc)):
            rec.update(status="BLOCKED",error_code="QUEUE_TIME_GATE")
            receipts.append(rec)
            break
        attempts+=1
        try:
            raw,r=capture(dest,m+"-institutional",URLS[m],p,lambda:fetch(m,p))
            rec.update(r)
            counts=inspect(raw,m,d)
            if counts["ARITHMETIC_MATCH"]<500:
                raise ValueError("QUEUE_DAILY_COVERAGE")
            bodies[m]=decode(raw)
            rec.update(status="ARITHMETIC_CANDIDATE",counts=counts)
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError,requests.RequestException) as e:
            rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
        receipts.append(rec)
        print(m,"institutional",rec["status"],rec.get("error_code",""),flush=True)
        if rec["status"]=="BLOCKED":
            break
    return bodies,receipts,attempts
