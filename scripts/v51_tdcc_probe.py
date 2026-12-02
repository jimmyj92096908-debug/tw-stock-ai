"""Bounded official TDCC CSV research probe; no DB or model updates."""
import argparse
from collections import Counter,defaultdict
import csv
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_daily_bundle import file_meta
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_fusion_candidate_archive import NAME,key
from scripts.v51_daily_increment_research import secret_from_key
from scripts.v51_offline_launch import default_vault
from scripts.v51_mops_daily_score import digest

URL="https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"
PIN="5b4beaac1efef10bda4a5d508df98b2342203d9100a21293f3c71303f42d4a8f"
ROWS_PIN="713de9af40c3ab0dfcb509b6564bab0a06da2d645ffe52f379010ee2383859cf"
MAX=8*1024*1024
TW=timezone(timedelta(hours=8))
FIELDS=("資料日期","證券代號","持股分級","人數","股數","占集保庫存數比例%")
BOUNDS=((1,999),(1000,5000),(5001,10000),(10001,15000),(15001,20000),
        (20001,30000),(30001,40000),(40001,50000),(50001,100000),(100001,200000),
        (200001,400000),(400001,600000),(600001,800000),(800001,1000000),(1000001,None))

def day(s):
    if re.fullmatch(r"[0-9]{8}",s):
        d=date(int(s[:4]),int(s[4:6]),int(s[6:]))
    elif re.fullmatch(r"[0-9]{7}",s):
        d=date(int(s[:3])+1911,int(s[3:5]),int(s[5:]))
    else:
        d=date.fromisoformat(s)
        if d.isoformat()!=s:
            raise ValueError("TDCC_DATE")
    if d.weekday()>=5:
        raise ValueError("TDCC_WEEKDAY")
    return d

def integer(s,signed=False):
    if not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",s):
        raise ValueError("TDCC_INTEGER")
    v=int(s.replace(",",""))
    if abs(v)>10**14 or (not signed and v<0):
        raise ValueError("TDCC_INTEGER")
    return v

def percent(s,signed=False):
    if not re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{1,8})?",s):
        raise ValueError("TDCC_PERCENT")
    v=Decimal(s)
    if abs(v)>100 or (not signed and v<0):
        raise ValueError("TDCC_PERCENT")
    return v

def calculate(rows):
    if not (set(range(1,16))|{17})<=set(rows) or not set(rows)<=set(range(1,18)):
        raise ValueError("TDCC_INCOMPLETE_LEVELS")
    n,total,p=rows[17]
    if total<=0 or p!=100:
        raise ValueError("TDCC_TOTAL")
    for level,(lo,hi) in enumerate(BOUNDS,1):
        count,shares,pct=rows[level]
        if shares<count*lo or (hi is not None and shares>count*hi) or (count==0 and shares):
            raise ValueError("TDCC_TIER_BOUNDS")
        if abs(pct-Decimal(shares)*100/total)>Decimal(".01"):
            raise ValueError("TDCC_TIER_PERCENT")
    adj=rows.get(16,(None,0,None))
    # Keep nonzero adjustment separate. Do not guess the source sign or allocate it to any tier.
    if adj[0] not in (None,0) or adj[1]!=0 or adj[2] not in (None,Decimal(0)):
        raise ValueError("TDCC_NONZERO_ADJUSTMENT_REVIEW")
    if (sum(rows[i][0] for i in range(1,16))!=n
        or sum(rows[i][1] for i in range(1,16))!=total):
        raise ValueError("TDCC_TOTAL_RECONCILIATION")
    def shares(levels):
        return sum(rows[i][1] for i in levels)
    def holders(levels):
        return sum(rows[i][0] for i in levels)
    def ratio(v):
        return str((Decimal(v)*100/total).quantize(Decimal(".000001")))
    big=shares(range(12,16))
    mega=shares((15,))
    return {"total_shares":total,"total_holders":n,"big_shares":big,
        "big_holders":holders(range(12,16)),"mega_shares":mega,"mega_holders":holders((15,)),
        "big_pct":ratio(big),"mega_pct":ratio(mega),"small_pct":ratio(shares(range(1,4)))}

def parse(raw,roster,observed,*,on_adjustment=None):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX or observed.utcoffset() is None:
        raise ValueError("TDCC_INPUT")
    try:
        text=raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text=raw.decode("cp950")
    reader=csv.reader(io.StringIO(text),strict=True)
    header=[s.strip().replace("佔","占").replace("％","%") for s in next(reader,[])]
    if len(header)!=6 or set(header)!=set(FIELDS):
        raise ValueError("TDCC_HEADER")
    order=[header.index(f) for f in FIELDS]
    by=defaultdict(dict)
    dates=set()
    bad=set()
    all_codes=set()
    count=0
    for row in reader:
        count+=1
        if count>150000 or len(row)!=6:
            raise ValueError("TDCC_ROW_WIDTH_OR_LIMIT")
        d,s,l,n,v,p=[row[i].strip() for i in order]
        dates.add(day(d))
        all_codes.add(s)
        if s not in roster:
            continue
        if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in ("1589","1808"):
            raise ValueError("TDCC_SCOPE")
        if not re.fullmatch(r"(?:[1-9]|1[0-7])",l):
            bad.add(s)
            continue
        level=int(l)
        if level in by[s]:
            bad.add(s)
            continue
        try:
            by[s][level]=(None if level==16 and n in ("","-","--") else integer(n,level==16),
                          integer(v,level==16),
                          None if level==16 and p in ("","-","--") else percent(p,level==16))
        except ValueError:
            bad.add(s)
    if len(dates)!=1:
        raise ValueError("TDCC_MULTIPLE_DATES")
    asof=next(iter(dates))
    age=(observed.astimezone(TW).date()-asof).days
    if not 0<=age<=14:
        raise ValueError("TDCC_STALE_OR_FUTURE")
    accepted=[]
    blocked=Counter()
    for s,m in sorted(roster.items()):
        if s in bad:
            blocked["INVALID_OR_DUPLICATE_TIER"]+=1
        elif s not in by:
            blocked["MISSING_STOCK"]+=1
        else:
            try:
                result=calculate(by[s])
            except ValueError as e:
                blocked[str(e)]+=1
                if str(e)=="TDCC_NONZERO_ADJUSTMENT_REVIEW" and on_adjustment is not None:
                    on_adjustment(s,m,by[s].copy())
                continue
            accepted.append({"stock_id":s,"market":m,"as_of_date":asof.isoformat(),**result})
    if len(accepted)+sum(blocked.values())!=len(roster):
        raise ValueError("TDCC_CONSERVATION")
    return {"as_of_date":asof.isoformat(),"source_rows":count,"source_security_codes":len(all_codes),
            "roster_rows":len(roster),"matched_verified_rows":len(accepted),"blocked_counts":dict(blocked),
            "coverage_by_market":dict(Counter(r["market"] for r in accepted)),"rows":accepted}

def change(old,new,weeks):
    if weeks not in (1,4,12) or any(old[k]!=new[k] for k in ("market","stock_id")):
        raise ValueError("TDCC_CHANGE_IDENTITY")
    a,b=day(old["as_of_date"]),day(new["as_of_date"])
    if (b-timedelta(days=b.weekday())-(a-timedelta(days=a.weekday()))).days!=weeks*7:
        return {"status":"MISSING_EXACT_WEEK_ENDPOINT"}
    if old["total_shares"]!=new["total_shares"]:
        return {"status":"TDCC_DENOMINATOR_CHANGED_REVIEW"}
    return {"status":"OWNERSHIP_STRUCTURE_CHANGE_ONLY","big_pct_delta_pp":str(Decimal(new["big_pct"])-Decimal(old["big_pct"])),
            "big_share_delta":new["big_shares"]-old["big_shares"],
            "big_holder_delta":new["big_holders"]-old["big_holders"],
            "individual_transfer_or_sale_identified":False}

def roster_from_archive(root,secret):
    p=root/NAME
    meta=file_meta(root,p,MAX_STATE+100)
    raw=read_bounded(p,MAX_STATE+100)
    if meta["sha256"]!=PIN or hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError("TDCC_ROSTER_PIN")
    obj=open_state(raw,key(secret))
    if (obj["schema"]!="V51_FINANCIAL_FUSION_CANDIDATES_V1" or obj["rows_sha256"]!=ROWS_PIN
        or digest(obj["rows"])!=ROWS_PIN or obj["source_signal_date"]!="2026-12-01"):
        raise ValueError("TDCC_ROSTER_BINDING")
    result={r["stock_id"]:r["market"] for r in obj["rows"]}
    if len(result)!=len(obj["rows"]) or len(result)!=1429 or not set(result.values())=={"twse","tpex"}:
        raise ValueError("TDCC_ROSTER_COUNT")
    return result

def fetch():
    import requests
    with requests.get(URL,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"text/csv"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        if r.status_code!=200:
            raise ValueError("TDCC_HTTP_STATUS_"+str(r.status_code))
        out=bytearray()
        for chunk in r.iter_content(65536):
            out.extend(chunk)
            if len(out)>MAX:
                raise ValueError("TDCC_RESPONSE_LIMIT")
        if not out:
            raise ValueError("TDCC_EMPTY_RESPONSE")
        return bytes(out)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.home()/"TwStockPrivate")
    p.add_argument("--vault",type=Path)
    p.add_argument("--retrieve",action="store_true",required=True)
    a=p.parse_args()
    root=a.root
    if any(_is_reparse(x) for x in (root,*root.parents)):
        raise ValueError("TDCC_ROOT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault or default_vault(os.environ)))
    try:
        roster=roster_from_archive(root,secret)
    finally:
        del secret
    folder=root/"v51-tdcc-probe-first"
    folder.mkdir(exist_ok=False)
    raw=fetch()
    stamp=datetime.now(timezone.utc)
    with (folder/"source.csv").open("xb") as f:
        f.write(raw)
    receipt={"source":URL,"raw_sha256":hashlib.sha256(raw).hexdigest(),"size":len(raw),"captured_at_utc":stamp.isoformat()}
    with (folder/"receipt.json").open("x",encoding="utf-8") as f:
        json.dump(receipt,f,indent=2)
    if read_bounded(folder/"source.csv",MAX)!=raw:
        raise ValueError("TDCC_SOURCE_DRIFT")
    r=parse(raw,roster,stamp)
    rows=r.pop("rows")
    result={"status":"TDCC_SOURCE_AND_CONCENTRATION_PROBE_COMPLETE",**r,"receipt":receipt,
        "candidate_rows_sha256":digest(rows),"scope":"Dec 1 research roster, not full active market",
        "nonzero_adjustment_quarantined":True,"historical_weekly_changes_calculated":0,
        "individual_transfer_or_sale_identified":False,"historical_publication_time_verified":False,
        "http_request_attempts":1,"approved_training_rows":0,"new_predictions_issued":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}
    with (folder/"report.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
