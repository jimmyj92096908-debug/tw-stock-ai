"""Read-only source schema diagnostics; never admit a quote or score a model."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import requests
from scripts.v51_full_scope_technical import (
    FULL_URL,FULL_MAX_BYTES,SECOND,full_params,bounded_full,parse_full,
    read_bounded,write_json,_is_reparse,LIMIT,error_code,MANIFEST)

PIN="d5be2959980468e3ae68b1a51a5e22d7072d21cf2f15ffbb9436326a6977adf4"
SIZE=11420800
STAMP="2026-12-01T03:52:18.513996+00:00"
JOIN_PIN="c48824f9d083be84e8ba4cda016b7827e913fd73ab081730f7ed163f11dd6071"
CANDIDATE="https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes"
PARAMS={"date":"2026/11/26","response":"json"}
DATE_RE=re.compile(r"(?<!\d)(?:\d{2,4}[/.-]\d{1,2}[/.-]\d{1,2}|\d{2,4}年\d{1,2}月\d{1,2}日)(?!\d)")
TERMS=("上櫃股票行情","上櫃股票每日收盤行情","不含定價","含等價","零股","盤後","鉅額交易","成交股數","成交仟股","成交張數")
SAFE_LABEL=re.compile(r"[\u3400-\u9fffA-Za-z0-9（）()、／/，,：:％% ._+-]{1,100}")

def clean(s):
    return re.sub(r"\s+"," ",s).strip()

def label(s):
    s=clean(s)
    return s if SAFE_LABEL.fullmatch(s) else None

def dates(s):
    return sorted(set(DATE_RE.findall(s)))[:40]

class Shape(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]
        self.active=None
        self.cell=None
        self.inert=0
        self.parts=[]
        self.heads=[]
        self.tables=[]
        self.header_rows=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):
            self.inert+=1
        if self.inert:
            return
        if tag in ("title","h1","h2","h3","caption"):
            self.active=(tag,[])
        if tag=="table":
            self.stack.append({"rows":0,"headers":[],"row":[],"has_th":False})
        elif tag=="tr" and self.stack:
            self.stack[-1]["row"]=[]
            self.stack[-1]["has_th"]=False
        elif tag in ("td","th") and self.stack:
            self.cell=[]
            self.stack[-1]["has_th"] |= tag=="th"
    def handle_data(self,data):
        if self.inert:
            return
        if data.strip():
            self.parts.append(data)
        if self.active is not None:
            self.active[1].append(data)
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("script","style"):
            self.inert=max(0,self.inert-1)
            return
        if self.inert:
            return
        if self.active is not None and tag==self.active[0]:
            s=label("".join(self.active[1]))
            if s and len(self.heads)<30:
                self.heads.append(s)
            self.active=None
        if tag in ("td","th") and self.stack and self.cell is not None:
            self.stack[-1]["row"].append(clean("".join(self.cell)))
            self.cell=None
        elif tag=="tr" and self.stack:
            t=self.stack[-1]
            t["rows"]+=1
            row=t["row"]
            if (t["has_th"] or any("成交股數" in v or "成交仟股" in v for v in row)) and len(t["headers"])<8:
                t["headers"].append([label(v) for v in row[:30]])
        elif tag=="table" and self.stack:
            t=self.stack.pop()
            if len(self.tables)<40:
                self.tables.append({"rows":t["rows"],"headers":t["headers"]})
            self.cell=None

def html_shape(raw):
    for encoding in ("utf-8-sig","cp950"):
        try:
            body=raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("HTML_ENCODING")
    p=Shape()
    p.feed(body)
    p.close()
    visible=" ".join(p.parts)
    compact=re.sub(r"\s+","",visible)
    return {"encoding":encoding,"visible_dates":dates(visible),
            "headings":p.heads,"visible_scope_terms":[t for t in TERMS if t in compact],
            "tables":p.tables,"unclosed_tables":len(p.stack),
            "json_like_prefix":body.lstrip().startswith(("{","["))}

def json_shape(raw):
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict):
        raise ValueError("JSON_OBJECT_REQUIRED")
    out={"root_keys":sorted(k for k in obj if isinstance(k,str) and re.fullmatch(r"[A-Za-z0-9_]{1,60}",k)),
         "root_date_values":{},"root_titles":{},"tables":[]}
    def inspect_table(t):
        if not isinstance(t,dict):
            return
        fields=t.get("fields")
        rows=t.get("data",t.get("aaData"))
        titles={k:label(t[k]) for k in ("title","subtitle","stat") if isinstance(t.get(k),str)}
        ds={k:t[k] for k in ("date","reportDate","tradeDate") if isinstance(t.get(k),str)
            and re.fullmatch(r"[0-9/.-]{6,14}",t[k])}
        out["tables"].append({"titles":titles,"date_values":ds,"title_dates":dates(" ".join(v for v in titles.values() if v)),
            "fields":[label(v) if isinstance(v,str) else None for v in fields[:40]] if isinstance(fields,list) else None,
            "row_count":len(rows) if isinstance(rows,list) else None,
            "first_row_width":len(rows[0]) if isinstance(rows,list) and rows and isinstance(rows[0],list) else None})
    inspect_table(obj)
    if isinstance(obj.get("tables"),list):
        for t in obj["tables"][:30]:
            inspect_table(t)
    return out

def pinned_html(path):
    r=json.loads(read_bounded(path,LIMIT))
    if (r.get("status")!="HISTORICAL_NEXT_SESSION_PARTIAL_FEATURE_JOIN_COMPLETE"
        or r.get("historical_joined_rows")!=901 or r.get("historical_joined_feature_sha256")!=JOIN_PIN
        or r.get("historical_model_score_rows")!=0 or r.get("manifest_sha256")!=MANIFEST
        or r.get("normalized_chip_pin_verified") is not True or r.get("model_release")!="BLOCKED"):
        raise ValueError("PRIOR_JOIN_DRIFT")
    expected={"date":SECOND,"source":FULL_URL,"params":full_params(SECOND),
              "raw_sha256":PIN,"size":SIZE,"captured_at_utc":STAMP}
    entries=r["full_scope_receipts"]
    if len(entries)!=1 or entries[0]!={**expected,"status":"BLOCKED","error_type":"ValueError","error_code":"FULL_SCOPE_OR_DATE"}:
        raise ValueError("PRIOR_SOURCE_DRIFT")
    folder=path.with_suffix("")
    receipt=folder/("tpex-full-"+SECOND+".receipt.json")
    body=folder/("tpex-full-"+SECOND+".response.html")
    if any(_is_reparse(x) for x in (path,folder,receipt,body)):
        raise ValueError("REPARSE_PATH")
    if json.loads(read_bounded(receipt,16384))!=expected:
        raise ValueError("HTML_RECEIPT_DRIFT")
    raw=read_bounded(body,FULL_MAX_BYTES)
    if len(raw)!=SIZE or hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError("HTML_BODY_DRIFT")
    return raw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prior-report",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--probe-json",action="store_true")
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("OUTPUT_EXISTS")
    raw=pinned_html(a.prior_report)
    result={"status":"TPEx_FULL_SCOPE_SCHEMA_DIAGNOSTIC_COMPLETE",
            "legacy_html_sha256":PIN,"legacy_html_bytes":SIZE,
            "legacy_html_shape":html_shape(raw),"prior_901_join_verified_by_report":True,
            "http_request_attempts":0,"candidate_source":None,"candidate_schema":None,
            "quote_source_admitted":False,"volume_scope_verified":False,
            "historical_snapshot_modified":False,"new_predictions_issued":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    if a.probe_json:
        folder=a.output.with_suffix("")
        folder.mkdir(exist_ok=False)
        receipt={"source":CANDIDATE,"params":PARAMS}
        result["http_request_attempts"]=1
        try:
            with requests.get(CANDIDATE,params=PARAMS,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                              timeout=(10,35),stream=True,allow_redirects=False) as resp:
                receipt["http_status"]=resp.status_code
                if resp.status_code!=200:
                    raise ValueError("HTTP_STATUS_"+str(resp.status_code))
                body=bounded_full(resp.iter_content(65536),4_000_000)
            receipt.update(size=len(body),raw_sha256=hashlib.sha256(body).hexdigest(),
                           captured_at_utc=datetime.now(timezone.utc).isoformat())
            dest=folder/"candidate.response"
            with dest.open("xb") as f:
                f.write(body)
            write_json(folder/"candidate.receipt.json",receipt)
            if read_bounded(dest,4_000_000)!=body:
                raise ValueError("CANDIDATE_READBACK")
            result["candidate_schema"]=json_shape(body)
            receipt["status"]="STRUCTURE_ONLY_NOT_ADMITTED"
        except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
            receipt.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
        result["candidate_source"]=receipt
    write_json(a.output,result)
    print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))

if __name__=="__main__":
    main()
