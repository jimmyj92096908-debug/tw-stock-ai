"""Deduplicate exact validation path gaps and inspect existing official caches offline."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_gap_cache_triage import classify
from scripts.v60_validation_label_audit import EXPECTED

FEATURE_SHA="845d944cb4830c5b34a2008695e5eaeb246d88d0836d91cfd3d2b27ca7206ebc"
DEFECTS={5:62,20:133}
LABEL_MARKETS={5:{"twse":28,"tpex":15},20:{"twse":33,"tpex":19}}
EDGE_COUNTS={5:23,20:15}

def collect(report,calendar):
    if (report.get("status")!="V60_VALIDATION_LABEL_PATH_AUDIT_COMPLETE"
        or report.get("keyed_feature_sha256")!=FEATURE_SHA
        or report.get("research_rows")!=1005064 or report.get("research_dates")!=810
        or report.get("no_label_repairs") is not True or report.get("model_release")!="BLOCKED"):
        raise ValueError("GAP_PLAN_PARENT")
    index={d:i for i,d in enumerate(calendar)}
    if len(index)!=len(calendar) or calendar!=sorted(calendar):
        raise ValueError("GAP_PLAN_CALENDAR")
    groups=defaultdict(set)
    refs=defaultdict(set)
    edges=set()
    results=report["results"]
    if [r["horizon"] for r in results]!=[5,20]:
        raise ValueError("GAP_PLAN_HORIZONS")
    for r in results:
        h=r["horizon"]
        if tuple(r[k] for k in ("validation_windows","complete_validation_windows","missing_validation_labels",
          "diagnostic_windows","missing_diagnostic_labels"))!=EXPECTED[h]:
            raise ValueError("GAP_PLAN_COUNTS")
        seen=set();keys=set();markets=Counter();edge_count=0
        for rec in r["records"]:
            m,s,d,e=(rec[k] for k in ("market","stock_id","signal_date","exit_date"))
            label=(h,m,s,d)
            if (rec["horizon"]!=h or m not in ("twse","tpex") or not re.fullmatch(r"[1-9][0-9]{3}",s)
                or s in ("1589","1808") or d not in index or e not in index or not d.startswith("2025")
                or not e.startswith("2025") or index[e]-index[d]!=h or label in seen or not rec["defects"]):
                raise ValueError("GAP_PLAN_LABEL")
            seen.add(label);markets[m]+=1
            local=set();edge=False
            for v in rec["defects"]:
                day=v["date"]
                if (day not in index or not index[d]<index[day]<=index[e] or day in local
                    or v["reason"]!="ABSENT_OR_ALL_ZERO" or any(type(v[k]) is not int or v[k]!=0 for k in ("open","close","volume"))
                    or v["entry_session"] is not (index[day]==index[d]+1) or v["exit_session"] is not (day==e)):
                    raise ValueError("GAP_PLAN_DEFECT")
                local.add(day);key=(m,s,day)
                keys.add(key);groups[m,day].add(s);refs[key].add(label)
                if v["entry_session"] or v["exit_session"]:
                    edges.add(key);edge=True
            edge_count+=int(edge)
        if (len(seen)!=EXPECTED[h][2] or len(keys)!=DEFECTS[h] or dict(markets)!=LABEL_MARKETS[h]
            or edge_count!=EDGE_COUNTS[h] or r["unique_defective_security_sessions"]!=len(keys)
            or r["unique_affected_securities"]!=len({(x[1],x[2]) for x in seen})
            or sorted({x[3] for x in seen})!=r["affected_windows"]):
            raise ValueError("GAP_PLAN_DETAIL_PARITY")
    return groups,refs,edges

def inspect_groups(groups,refs,edges,root,*,triage=classify):
    jobs=[]
    totals=Counter()
    for (m,d),codes in sorted(groups.items()):
        r=triage({(m,d):codes},root)["markets"][m]["counts"]
        if r["gap_keys"]!=len(codes):
            raise ValueError("GAP_PLAN_CACHE_PARITY")
        totals.update(r)
        jobs.append({"market":m,"date":d,"stock_ids":sorted(codes),
            "affected_label_count":len(set().union(*(refs[m,s,d] for s in codes))),
            "entry_or_exit_stock_ids":sorted(s for s in codes if (m,s,d) in edges),
            "cache_counts":r})
    if sum(len(x) for x in groups.values())!=len(refs) or totals["gap_keys"]!=len(refs):
        raise ValueError("GAP_PLAN_CONSERVATION")
    return {"unique_security_sessions":len(refs),"market_date_groups":len(jobs),
        "cross_horizon_duplicate_sessions":sum(DEFECTS.values())-len(refs),
        "entry_or_exit_unique_sessions":len(edges),
        "cache_totals":dict(totals),"market_date_groups_by_market":dict(Counter(x["market"] for x in jobs)),
        "jobs":jobs}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    source=a.root/"v60-validation-label-audit-20261202.json"
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json"
        or any(_is_reparse(x) or not x.is_dir() for x in (a.root,*a.root.parents))
        or _is_reparse(source) or not source.is_file()):
        raise ValueError("GAP_PLAN_PATH")
    try:
        a.output.lstat()
    except FileNotFoundError:
        pass
    else:
        raise ValueError("GAP_PLAN_OUTPUT_EXISTS")
    raw=read_bounded(source,2*1024*1024)
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("GAP_PLAN_REFERENCE")
    groups,refs,edges=collect(json.loads(raw),calendar)
    r={"status":"V60_VALIDATION_GAP_CACHE_PLAN_COMPLETE",
       "parent_report_sha256":hashlib.sha256(raw).hexdigest(),
       **inspect_groups(groups,refs,edges,a.root),
       "parent_local_report_not_independently_authenticated":True,
       "cache_candidates_not_approved_repairs":True,
       "tpex_cache_date_independent_verification_pending":True,
       "no_cache_candidate_does_not_prove_suspension":True,
       "approved_new_rows":0,"approved_training_rows":0,"http_requests":0,
       "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}
    write_json(a.output,r)
    print(json.dumps({k:v for k,v in r.items() if k!="jobs"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
