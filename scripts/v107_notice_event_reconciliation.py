"""Offline five-year notice archive reconciliation. Research candidates only."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
from scripts import v107_resumable_notice_history as hist

p=hist.p
prior=hist.prior
semantic=hist.semantic
require=p.require
OWNER_BYTES=15691130
TW_FIELDS=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比")
MAX_OUTPUT=128*1024**2

def canonical(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def digest(x):
    return p.sha(canonical(x))

def eligible(s):
    return bool(re.fullmatch(r"[1-9][0-9]{3}",s)) and s not in ("1589","1808")

def candidates(m,k,month,raw,summary):
    a,b=hist.bounds(month)
    if k=="attention":
        if m=="twse":
            t=hist.tw_table(raw)
            require(tuple(t["fields"])==TW_FIELDS,"TW_FIELDS")
            di=5;si=1;ni=2;ci=3;ri=4;day=hist.tw_attention_date
        else:
            ts=[t for t in prior.decode(raw)["tables"] if tuple(t["fields"])==prior.TP_ATT_FIELDS]
            require(len(ts)==1,"TP_FIELDS")
            t=ts[0];di=5;si=1;ni=2;ci=3;ri=4;day=prior.roc
        rows=t["data"]
        require(len(rows)==summary["source_rows"],"ATTENTION_ROW_PARITY")
        for i,row in enumerate(rows):
            d=day(row[di]);sid=row[si]
            require(a<=d<=b,"ATTENTION_SCOPE")
            require(isinstance(row[ri],str) and row[ri].strip(),"ATTENTION_REASON")
            yield (m,k,sid,d),{"name":row[ni],"reported_count":row[ci],"reason":row[ri]},i,digest(row),eligible(sid)
    else:
        x=semantic.parse(m,raw,a,b,history=True)
        obj=prior.decode(raw);rows=obj["data"] if m=="twse" else obj["tables"][0]["data"]
        require(x["source_rows"]==summary["source_rows"] and x["candidate_rows"]==summary["candidate_rows"],"DISPOSITION_ROW_PARITY")
        # Outside-window observations are accounted for but not admitted.
        for c in x["candidates"]:
            i=c["raw_row_index"];row=rows[i]
            require(p.sha(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode())==c["raw_row_sha256"],"ROW_HASH")
            payload={key:value for key,value in c.items() if key not in (
                "market","stock_id","announcement_date","raw_row_index","raw_row_sha256",
                "announcement_in_window","scheduled_interval_overlaps_window","eligible_four_digit_candidate",
                "historical_available_at")}
            payload.update(name=row[3],reported_count=row[4],measure_text=row[8])
            if m=="twse":payload["remarks"]=row[9]
            yield (m,k,c["stock_id"],c["announcement_date"]),payload,i,digest(row),eligible(c["stock_id"])

class Ledger:
    def __init__(self):
        self.groups={};self.counts=Counter();self.excluded=Counter();self.seen=set()
    def add(self,key,payload,source,index,row_hash,admissible):
        m,k,sid,d=key
        ref=(source["job"],index)
        require(ref not in self.seen,"DUPLICATE_SOURCE_ROW")
        self.seen.add(ref)
        self.counts[m+"/"+k]+=1
        if not admissible:
            self.excluded[m+"/"+k]+=1
            return
        h=digest(payload)
        versions=self.groups.setdefault(key,{})
        v=versions.setdefault(h,{"payload":payload,"observations":[]})
        require(v["payload"]==payload,"PAYLOAD_HASH_COLLISION")
        v["observations"].append({"job":source["job"],"source_sha256":source["sha256"],
            "captured_at_utc":source["captured_at_utc"],"row_index":index,"canonical_row_sha256":row_hash})
    def records(self):
        for key,versions in sorted(self.groups.items()):
            m,k,sid,d=key
            yield {"market":m,"kind":k,"stock_id":sid,"announcement_date":d,
                "identity_sha256":digest(key),"historical_available_at":None,
                "status":"MULTIPLE_VARIANTS_REVIEW" if len(versions)>1 else "RETROSPECTIVE_CANDIDATE",
                "variants":[{"payload_sha256":h,**v} for h,v in sorted(versions.items())],
                "historical_roster_verified":False,"model_admitted":False}
    def summary(self):
        out={}
        for m,k in p.URLS:
            label=m+"/"+k
            groups=[vs for key,vs in self.groups.items() if key[:2]==(m,k)]
            n=sum(len(v["observations"]) for vs in groups for v in vs.values())
            variants=sum(len(vs) for vs in groups)
            require(n+self.excluded[label]==self.counts[label],"LEDGER_CONSERVATION")
            out[label]={"candidate_observations":self.counts[label],"excluded_code_observations":self.excluded[label],
                "eligible_code_observations":n,"distinct_identity_groups":len(groups),
                "distinct_payload_variants":variants,"exact_payload_repeat_observations":n-variants,
                "multiple_variant_groups":sum(len(vs)>1 for vs in groups),
                "roster_verified_groups":0}
        return out

def check_parent(report):
    require(report["status"]=="V107D_BATCH_COMPLETE" and report["parsed_source_month_jobs"]==244
        and report["total_source_month_jobs"]==244 and report["all_four_parsed_months"]==61
        and report["parsed_months_by_source"]=={m+"/"+k:61 for m,k in p.URLS}
        and report["recovered_source_month_jobs"]==2 and report["quarantined_source_month_jobs"]==0
        and not report["blocked"] and report["store_bytes"]==OWNER_BYTES
        and report["model_release"]=="BLOCKED" and report["approved_training_rows"]==0
        and report["production_neon_writes"]==report["line_messages_sent"]==0,"PARENT_GATE")

def run(root,folder,recent,parent,out):
    root,folder,recent,parent,out=map(lambda x:Path(x).absolute(),(root,folder,recent,parent,out))
    require(folder.parent==recent.parent==parent.parent==out.parent==root and not out.exists() and not out.is_symlink(),"PRIVATE_OUTPUT")
    store=root/hist.STORE
    require(not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,folder,recent,store,*root.parents)),"PRIVATE_ROOT")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_SPACE")
    parent_raw=p.read_bounded(parent,p.MAX);report=prior.decode(parent_raw);check_parent(report)
    fields=hist.baseline(folder,recent)
    require(fields==TW_FIELDS,"BASELINE_FIELDS")
    lock=store/".lock";lock.mkdir(exist_ok=False)
    try:
        expected={f"{month}-{m}-{k}":(m,k,month) for month in hist.months() for m,k in p.URLS}
        require(len(expected)==244 and {x.name for x in store.iterdir() if x!=lock}==set(expected),"ARCHIVE_ROSTER")
        require(hist.usage(store)==OWNER_BYTES,"ARCHIVE_BYTES")
        ledger=Ledger();manifest=[];counts=Counter();per_year=defaultdict(Counter);placeholder_dates=[]
        last_receipts={f"{r['month']}-{r['market']}-{r['kind']}":r for r in report["new_receipts"]}
        require(set(last_receipts)=={f"2026-10-{m}-{k}" for m,k in p.URLS},"LAST_BATCH_ROSTER")
        recovered={r["job"]:r for r in report["recovered_receipts"]}
        require(set(recovered)==set(hist.REVIEWED_PLACEHOLDER_PINS),"RECOVERED_ROSTER")
        for i,(name,(m,k,month)) in enumerate(sorted(expected.items()),1):
            path=store/name
            require(path.is_dir() and not p._is_reparse(path),"JOB_FOLDER")
            require({x.name for x in path.iterdir()}=={"source.raw","receipt.json"},"JOB_FILES")
            r=hist.replay_reviewed_placeholder(path) if name in hist.REVIEWED_PLACEHOLDER_PINS else hist.read_job(path,m,k,month,fields)
            if name in last_receipts:require(r==last_receipts[name],"LAST_BATCH_RECEIPT_PARITY")
            if name in recovered:require({"job":name,**r}==recovered[name],"RECOVERED_RECEIPT_PARITY")
            raw=p.read_bounded(path/"source.raw",p.MAX)
            require(p.sha(raw)==r["sha256"],"RAW_HASH")
            s=r["summary"];label=m+"/"+k
            source={"job":name,"sha256":r["sha256"],"captured_at_utc":r["captured_at_utc"]}
            manifest.append({**source,"bytes":len(raw),"receipt_sha256":p.sha(p.read_bounded(path/"receipt.json",p.MAX)),
                "summary_sha256":digest(s)})
            n=0
            for key,payload,index,row_hash,admissible in candidates(m,k,month,raw,s):
                ledger.add(key,payload,source,index,row_hash,admissible);n+=1
            if k=="disposition":
                placeholders=s["no_new_notice_placeholder_dates"]
                require(n==s["candidate_rows"] and s["source_rows"]==n+len(placeholders)+s["outside_window_count"],"SOURCE_CONSERVATION")
                counts["placeholder_rows"]+=len(placeholders);counts["outside_window_rows"]+=s["outside_window_count"]
                placeholder_dates.extend({"job":name,"date":d} for d in placeholders)
            else:require(n==s["source_rows"],"SOURCE_CONSERVATION")
            counts["source_rows"]+=s["source_rows"];counts["candidate_observations"]+=n
            per_year[month[:4]][label]+=n
            if i%40==0:print(f"REPLAY {i}/244",flush=True)
        require(counts["source_rows"]==counts["candidate_observations"]+counts["placeholder_rows"]+counts["outside_window_rows"],"ARCHIVE_CONSERVATION")
        require(sum(ledger.counts.values())==counts["candidate_observations"],"ARCHIVE_LEDGER_PARITY")
        require(hist.usage(store)==OWNER_BYTES,"ARCHIVE_BYTES_CHANGED")
        out.mkdir(exist_ok=False)
        h=hashlib.sha256();written=0;n=0
        with (out/"events.jsonl").open("xb") as f:
            for x in ledger.records():
                raw=canonical(x)+b"\n";written+=len(raw)
                require(written<=MAX_OUTPUT,"OUTPUT_CAP")
                f.write(raw);h.update(raw);n+=1
        require(n==len(ledger.groups),"EVENT_COUNT")
        replay=hashlib.sha256()
        with (out/"events.jsonl").open("rb") as f:
            for chunk in iter(lambda:f.read(65536),b""):replay.update(chunk)
        require(replay.hexdigest()==h.hexdigest(),"EVENT_READBACK")
        p.write_json(out/"manifest.json",manifest)
        p.write_json(out/"no-new-notice-dates.json",placeholder_dates)
        result={"status":"V107E_RETROSPECTIVE_RECONCILIATION_COMPLETE","verified_source_month_jobs":len(manifest),
            "archive_bytes":OWNER_BYTES,"parent_report_sha256":p.sha(parent_raw),"manifest_sha256":digest(manifest),
            "counts":dict(counts),"by_source":ledger.summary(),"candidate_observations_by_year":dict(per_year),
            "event_identity_groups":n,"events_jsonl_sha256":h.hexdigest(),"events_jsonl_bytes":written,
            "identity_definition":"market/kind/stock_id/announcement_date; exact semantic payload variants retained",
            "multiple_variants_not_resolved_as_revisions":True,"excluded_code_observations_retained_in_raw_archive":True,
            "absence_not_normal_trading":True,"historical_coverage_verified":False,"publication_vintage_verified":False,
            "historical_roster_verified":False,"approved_training_rows":0,"approved_disposition_rows":0,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}
        p.write_json(out/"report.json",result)
        return result
    finally:lock.rmdir()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","folder","recent","parent","output"):ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    print(json.dumps(run(a.root,a.folder,a.recent,a.parent,a.output),ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output/"report.json")

if __name__=="__main__":main()
