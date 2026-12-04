"""Retrospective notice/session features, not point-in-time certified features."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil
from scripts import v107_notice_event_reconciliation as e
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

p=e.p
require=p.require
OWNER_EVENTS_SHA="910d3a835551591badfa97c819a7c22dc69f2ffe927cf05bd9f165f749470f66"
OWNER_MANIFEST_SHA="0e04f5b120b813fa2b66c7d3f582cf61dfe64098308476daeec2de63a374b7bf"
OWNER_GROUPS=35918
OWNER_BYTES=37198859
MAX_OUTPUT=512*1024**2
MEASURES=("matching_minutes_candidate","precollection_text_observed","precollection_scope_candidate",
          "single_order_units_candidate","daily_cumulative_units_candidate","full_credit_collateral_text_observed")

def iso(x):
    require(isinstance(x,str) and date.fromisoformat(x).isoformat()==x,"DATE")
    return x

def validate(x):
    m,k,s,d=(x[z] for z in ("market","kind","stock_id","announcement_date"))
    require((m,k) in p.URLS and e.eligible(s),"IDENTITY")
    iso(d)
    require(e.digest((m,k,s,d))==x["identity_sha256"],"IDENTITY_HASH")
    require(x["historical_available_at"] is None and x["historical_roster_verified"] is False and x["model_admitted"] is False,"ADMISSION")
    vs=x["variants"]
    require(isinstance(vs,list) and len(vs)>0,"VARIANTS")
    hashes=set()
    for v in vs:
        h=e.digest(v["payload"])
        require(h==v["payload_sha256"] and h not in hashes and bool(v["observations"]),"VARIANT_HASH")
        hashes.add(h)
        if k=="disposition":
            z=v["payload"]
            require(d<=iso(z["scheduled_start"])<=iso(z["scheduled_end"]),"SCHEDULE")
            require(all(a in z for a in MEASURES),"MEASURES")
    require(x["status"]==("MULTIPLE_VARIANTS_REVIEW" if len(vs)>1 else "RETROSPECTIVE_CANDIDATE"),"VARIANT_STATUS")
    return m,k,s,d

def consensus(values):
    return values[0] if values and all(v==values[0] for v in values) else None

def build(calendar,events):
    """Sparse positive-observation panel. Next reference day lag is a research
    convention only; it does not prove historical publication availability."""
    require(bool(calendar) and calendar==sorted(set(calendar)),"CALENDAR")
    for d in calendar:iso(d)
    groups=defaultdict(list);seen=set()
    for x in events:
        m,k,s,d=validate(x)
        ident=x["identity_sha256"]
        require(ident not in seen,"DUPLICATE_GROUP");seen.add(ident)
        groups[m,s].append(x)
    for key in sorted(groups):
        yield from build_issuer(calendar,groups[key])

def build_issuer(calendar,events):
    n=len(calendar);slots=defaultdict(lambda:{"attention":set(),"active":[],"pending":[],"post":[],"ambiguous":[]})
    seen=set()
    for x in events:
        m,k,s,d=validate(x)
        ident=x["identity_sha256"]
        require(ident not in seen,"DUPLICATE_GROUP");seen.add(ident)
        first=bisect_right(calendar,d)
        if k=="attention":
            # Count distinct observed announcement dates, not report cumulative counts.
            for i in range(first,min(n,first+20)):
                slots[m,s,i]["attention"].add(d)
            continue
        vs=[v["payload"] for v in x["variants"]]
        intervals={(v["scheduled_start"],v["scheduled_end"]) for v in vs}
        if len(intervals)>1:
            # Preserve a bounded union of all variant observation windows.
            # Never resolve an interval based on current retrieval order.
            for a,b in intervals:
                end=bisect_right(calendar,b)
                if end<first:continue
                for i in range(first,min(n,end+20)):
                    slots[m,s,i]["ambiguous"].append(ident)
            continue
        a,b=next(iter(intervals))
        start=bisect_left(calendar,a);end=bisect_right(calendar,b)
        fields={key:consensus([v[key] for v in vs]) for key in MEASURES}
        conflicting=[key for key in MEASURES if any(v[key]!=vs[0][key] for v in vs)]
        common={"identity_sha256":ident,"measures":fields,"conflicting_measure_fields":conflicting}
        for i in range(first,min(start,n)):
            slots[m,s,i]["pending"].append(ident)
        for i in range(max(first,start),end):
            slots[m,s,i]["active"].append({**common,
                "elapsed_reference_sessions":i-start+1 if a>=calendar[0] else None,
                "remaining_reference_sessions":end-i-1 if b<=calendar[-1] else None})
        # A scheduled end is not actual release; do not label a recovery as verified.
        for i in range(max(first,end),min(n,end+20)):
            slots[m,s,i]["post"].append({"identity_sha256":ident,"sessions_after_scheduled_end":i-end+1})
    for (m,s,i),v in sorted(slots.items(),key=lambda z:(z[0][0],z[0][1],z[0][2])):
        active=v["active"];ambiguous=sorted(set(v["ambiguous"]))
        state=("SCHEDULE_CONFLICT_REVIEW" if ambiguous else
               "OVERLAPPING_SCHEDULE_CANDIDATES" if len(active)>1 else
               "SCHEDULED_DISPOSITION_CANDIDATE" if active else
               "ANNOUNCED_PENDING_SCHEDULE" if v["pending"] else
               "POST_SCHEDULE_OBSERVATION" if v["post"] else "ATTENTION_OBSERVED_LOOKBACK")
        measures=active[0]["measures"] if len(active)==1 and not ambiguous else {k:None for k in MEASURES}
        yield {"market":m,"stock_id":s,"date":calendar[i],"state":state,
               "observed_attention_dates_20":len(v["attention"]) or None,
               "attention_dates":sorted(v["attention"]),
               "active_schedule_candidates":active,"pending_schedule_ids":sorted(v["pending"]),
               "post_schedule_candidates":v["post"],"ambiguous_schedule_ids":ambiguous,
               "measure_candidates":measures,"actual_trading_status":None,
               "historical_available_at":None,"historical_roster_verified":False,
               "model_admitted":False}

def read_events(path):
    require(path.is_file() and not p._is_reparse(path) and path.stat().st_size==OWNER_BYTES,"EVENT_FILE")
    raw=path.read_bytes()
    require(p.sha(raw)==OWNER_EVENTS_SHA,"EVENT_SHA")
    rows=[e.prior.decode(line) for line in raw.splitlines()]
    require(len(rows)==OWNER_GROUPS,"EVENT_COUNT")
    return rows

def resolve_calendar(root,supplement=None):
    # Discover only immediate private archive directories containing the
    # known calendar cache filename pattern. Never download a replacement.
    choices=[Path(supplement).absolute()] if supplement is not None else sorted(
        x for x in root.iterdir() if x.is_dir() and not p._is_reparse(x)
        and not (x/".git").exists() and any(x.glob("twse-fmtqik-*.response.json")))
    failures=[]
    for path in choices:
        require(path.parent==root and path.is_dir() and not p._is_reparse(path),"CALENDAR_PRIVATE_SCOPE")
        try:
            return load_frozen_calendar(root,path),path.name
        except (ValueError,OSError,KeyError,TypeError) as exc:
            failures.append(path.name+":"+type(exc).__name__)
    raise ValueError("FROZEN_CALENDAR_NOT_FOUND: "+",".join(failures))

def run(root,ledger,supplement,out):
    root,ledger,out=map(lambda x:Path(x).absolute(),(root,ledger,out))
    require(ledger.parent==out.parent==root and not out.exists() and not out.is_symlink(),"PRIVATE_OUTPUT")
    require(not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,ledger,*root.parents)),"PRIVATE_ROOT")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_SPACE")
    report=e.prior.decode(p.read_bounded(ledger/"report.json",p.MAX))
    require(report["status"]=="V107E_RETROSPECTIVE_RECONCILIATION_COMPLETE" and report["verified_source_month_jobs"]==244
            and report["event_identity_groups"]==OWNER_GROUPS and report["events_jsonl_sha256"]==OWNER_EVENTS_SHA
            and report["manifest_sha256"]==OWNER_MANIFEST_SHA and report["approved_training_rows"]==0
            and report["model_release"]=="BLOCKED","PARENT_GATE")
    # V107E manifest is an array, not a JSON object. The fixed canonical
    # digest binds its complete contents before any candidate is written.
    manifest=json.loads(p.read_bounded(ledger/"manifest.json",p.MAX).decode("utf-8"))
    require(isinstance(manifest,list) and len(manifest)==244 and e.digest(manifest)==OWNER_MANIFEST_SHA,"MANIFEST")
    events=read_events(ledger/"events.jsonl")
    calendar,calendar_source=resolve_calendar(root,supplement)
    out.mkdir(exist_ok=False)
    counts=Counter();markets=Counter();h=hashlib.sha256();size=0
    with (out/"session-candidates.jsonl").open("xb") as f:
        for x in build(calendar,events):
            raw=e.canonical(x)+b"\n";size+=len(raw)
            require(size<=MAX_OUTPUT,"OUTPUT_CAP")
            f.write(raw);h.update(raw);counts[x["state"]]+=1;markets[x["market"]]+=1
    replay=hashlib.sha256()
    with (out/"session-candidates.jsonl").open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):replay.update(chunk)
    require(replay.hexdigest()==h.hexdigest(),"OUTPUT_SHA")
    result={"status":"V107F_RETROSPECTIVE_SESSION_CANDIDATES_COMPLETE","event_identity_groups":len(events),
        "calendar_sha256":EXPECTED_HASH,"reference_sessions":len(calendar),"calendar_supplement_directory":calendar_source,"tpex_uses_twse_reference_only":True,
        "sparse_candidate_rows":sum(counts.values()),"state_counts":dict(counts),"rows_by_market":dict(markets),
        "candidate_sha256":h.hexdigest(),"candidate_bytes":size,
        "next_reference_session_is_assumption_not_publication_proof":True,"missing_rows_not_normal_trading":True,
        "scheduled_end_not_actual_release":True,"historical_coverage_verified":False,"publication_vintage_verified":False,
        "historical_roster_verified":False,"approved_training_rows":0,"approved_disposition_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}
    p.write_json(out/"report.json",result)
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","ledger","output"):ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--supplement",type=Path)
    a=ap.parse_args()
    print(json.dumps(run(a.root,a.ledger,a.supplement,a.output),ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output/"report.json")

if __name__=="__main__":main()
