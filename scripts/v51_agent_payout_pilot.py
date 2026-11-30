"""Bounded transfer-agent historical payout pilot, no approved labels."""
import argparse
import datetime as dt
from decimal import Decimal, ROUND_DOWN
import hashlib
import json
from pathlib import Path
import re
import urllib.request
from scripts.v51_issuer_3416_cash_capture import Tables, NoRedirect, LIMIT, write_json

BASE="https://agency.capital.com.tw/Bulletin/Payable/1?SPID="
SPECS={
 "3416":("融程電訊股份有限公司","2023-06-30","194f7d65-b960-4dc9-83f2-b2e3e4f77d9d"),
 "1445":("大宇紡織股份有限公司","2023-06-30","8a4c927f-fbd4-452b-8217-1cd74891ddb5"),
 "1451":("年興紡織股份有限公司","2023-07-03","3b2c633f-b1ba-4576-a109-678cb8ddd15e"),
}
HEADER=("除息交易日","每股配發","除息基準日","最後過戶日","發放日","停止過戶日")
def compact(s):
    return "".join(s.split())

class AgencyTables(Tables):
    def __init__(self):
        super().__init__()
        self.heading=None
        self.headings=[]
    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if tag in ("h1","h2","h3","h4"):
            self.heading=[]
    def handle_data(self,data):
        super().handle_data(data)
        if self.heading is not None:
            self.heading.append(data)
    def handle_endtag(self,tag):
        super().handle_endtag(tag)
        if tag in ("h1","h2","h3","h4") and self.heading is not None:
            self.headings.append(compact("".join(self.heading)))
            self.heading=None

def parse(sid,raw):
    name,day,spid=SPECS[sid]
    if not raw or len(raw)>LIMIT:
        raise ValueError("body size")
    p=AgencyTables()
    p.feed(raw.decode("utf-8-sig",errors="strict"))
    p.close()
    if p.depth or name not in p.headings:
        raise ValueError("company heading or complete table missing")
    found=[(t,i) for t in p.tables for i,r in enumerate(t) if tuple(map(compact,r))==HEADER]
    if len(found)!=1:
        raise ValueError("historical header absent or ambiguous")
    t,i=found[0]
    rows=[r for r in t[i+1:] if r and r[0]==day]
    if len(rows)!=1 or len(rows[0])!=6:
        raise ValueError("historical row absent or duplicated")
    r=rows[0]
    m=re.fullmatch(r"([0-9]+(?:\.[0-9]{1,8})?)元",compact(r[1]))
    if not m or Decimal(m[1])<=0:
        raise ValueError("explicit positive per-share amount required")
    ex,record,last,pay=map(dt.date.fromisoformat,(r[0],r[2],r[3],r[4]))
    stop=re.fullmatch(r"(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})",r[5])
    if not stop:
        raise ValueError("stop-transfer dates missing")
    start,end=map(dt.date.fromisoformat,stop.groups())
    if not (ex<=last<start<=end==record<=pay):
        raise ValueError("date ordering conflict")
    out={"stock_id":sid,"market":"twse","ex_date":day,"company_name":name,
         "cash_ntd_per_share":m[1],"record_date":r[2],"last_transfer_date":r[3],
         "payment_date":r[4],"stop_transfer":r[5],"source_row":list(r),
         "source_url":BASE+spid,"raw_sha256":hashlib.sha256(raw).hexdigest()}
    if sid=="3416":
        amount=Decimal(m[1])
        out.update(issuer_historical_table_amount="5",exchange_component_previously_reported="4.763854",
                   matches_exchange_at_six_decimal_truncation=amount.quantize(Decimal("0.000001"),rounding=ROUND_DOWN)==Decimal("4.763854"),
                   precise_cached_candidate_matches=amount==Decimal("4.76385498"),
                   original_adjustment_announcement_verified=False)
    return out

def receipt(sid,raw,stamp):
    if not raw or len(raw)>LIMIT:
        raise ValueError("body size")
    when=dt.datetime.fromisoformat(stamp)
    if when.utcoffset()!=dt.timedelta(0) or when>dt.datetime.now(dt.timezone.utc):
        raise ValueError("invalid observation time")
    return {"schema":"v51-agent-payout-v1","stock_id":sid,"source_url":BASE+SPECS[sid][2],
            "http_status":200,"media_type":"text/html","raw_size_bytes":len(raw),
            "raw_sha256":hashlib.sha256(raw).hexdigest(),"observed_at_utc":stamp}

def verify(sid,path):
    with (path/"source.html").open("rb") as f:
        raw=f.read(LIMIT+1)
    with (path/"receipt.json").open("rb") as f:
        blob=f.read(16385)
    if len(blob)>16384:
        raise ValueError("receipt too large")
    rec=json.loads(blob)
    if not isinstance(rec,dict) or rec!=receipt(sid,raw,rec["observed_at_utc"]):
        raise ValueError("receipt mismatch")
    return {**parse(sid,raw),"receipt_content_consistency_verified":True,
            "observed_at_utc":rec["observed_at_utc"]}

def capture(sid,path):
    path.mkdir(exist_ok=False)
    url=BASE+SPECS[sid][2]
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0","Accept":"text/html","Accept-Encoding":"identity"})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
        if r.status!=200 or r.geturl()!=url or r.headers.get_content_type()!="text/html":
            raise ValueError("unexpected response")
        raw=r.read(LIMIT+1)
        stamp=dt.datetime.now(dt.timezone.utc).isoformat()
    rec=receipt(sid,raw,stamp)
    with (path/"source.html").open("xb") as f:
        f.write(raw)
    write_json(path/"receipt.json",rec)
    return verify(sid,path)

def batch(root,live=False):
    if live:
        root.mkdir(exist_ok=False)
    rows=[];errors={};attempts=0
    for sid in sorted(SPECS):
        try:
            if live:
                attempts+=1
                rows.append(capture(sid,root/sid))
            else:
                rows.append(verify(sid,root/sid))
        except (OSError,ValueError,KeyError,TypeError) as e:
            errors[sid]=type(e).__name__+": "+str(e)[:200]
    out={"status":"AGENT_PAYOUT_CANDIDATE_ONLY" if len(rows)==len(SPECS) else "AGENT_PAYOUT_PARTIAL_OR_UNAVAILABLE",
         "candidate_count":len(rows),"candidates":rows,"unresolved":errors,
         "http_request_attempts":attempts,"receipt_independently_authenticated":False,
         "historical_publication_time_verified":False,"cash_entitlement_verified":False,
         "corporate_action_coverage_verified":False,"new_cash_witnesses":0,
         "approved_total_return_rows":0,"approved_training_rows":0,"model_fit_runs":0,
         "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    if live:
        write_json(root/"batch_candidate.json",out)
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--capture",type=Path)
    g.add_argument("--verify",type=Path)
    a=p.parse_args()
    print(json.dumps(batch(a.capture or a.verify,a.capture is not None),indent=2,ensure_ascii=True,allow_nan=False))
