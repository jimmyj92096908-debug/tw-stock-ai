"""Offline V89 audit of authenticated V88 credit/SBL history.

Stream complete dates, preserve immutable sources, seal conservative per-date
research masks. Missing neighboring dates are explicitly NOT checked.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import shutil
from scripts import v88_resumable_credit_history as v88
from scripts.v51_next_lagged_chip import seal, open_state, MAX_STATE
from scripts.v51_continuation_seed import _is_reparse, secret_from_key
from scripts.v67_validation_research_bounds import require

NAMES={"credit":v88.v84.credit.FACTORS,"sbl":v88.v84.sbl.FACTORS}
GOOD={"DIRECT_MATCH","BOTH_MATCH_ZERO_OFFSET"}
OUTPUT_CAP=512*1024**2

def inventory(store,cal,known):
    allowed={"-".join((d,m,k)):(d,m,k) for d in cal for m in v88.MARKETS for k in v88.KINDS}
    done=set(known)&set(allowed.values())
    v88.usage(store)
    for p in sorted(store.iterdir()):
        if p==store/"RUN_LOCK":
            continue
        require(p.is_dir() and not _is_reparse(p) and p.name in allowed,"STORE_ENTRY")
        j=allowed[p.name]
        require(j not in known,"SEED_CACHE_COLLISION")
        done.add(j)
    return done

def load_day(d,done,known,store,key,roster):
    result={}
    receipts={}
    for m in v88.MARKETS:
        for k in v88.KINDS:
            j=(d,m,k)
            if j not in done:
                continue
            if j in known:
                rows,raw,sha,stamp,origin=known[j]
                new,stats=v88.parse(raw,*j,roster)
                require(rows==new and hashlib.sha256(raw).hexdigest()==sha,"SEED_PARITY")
            else:
                rows,r=v88.load_job(store/"-".join(j),j,key,roster)
                sha,stamp,stats=r["sha256"],r["captured_at_utc"],r["stats"]
                origin="V88_CACHE"
            require(all(x["market"]==m and x["report_date"]==d and roster.get(x["stock_id"])==m
                        and len(x["values"])==len(NAMES[k]) for x in rows),"ROW_IDENTITY")
            result[m,k]=v88.v85.index(rows)
            require(len(rows)==stats["reviewed"],"ROW_COUNT")
            receipts[m+"/"+k]={"sha256":sha,"captured_at_utc":stamp,"origin":origin}
    return result,receipts

def cross_status(a,b):
    if a is None or b is None:
        return "MISSING_ENDPOINT"
    if a==b==0:
        return "BOTH_ZERO"
    if a>0 and b==1000*a:
        return "SBL_1000_TIMES_CREDIT"
    return "OTHER_DIFFERENCE"

def daily_masks(rows,roster):
    masks=defaultdict(set)
    cross={}
    arithmetic=Counter()
    for m in v88.MARKETS:
        c,s=rows[m,"credit"],rows[m,"sbl"]
        counts=Counter()
        for sid,market in roster.items():
            if market!=m:
                continue
            a,b=c.get(sid,{}),s.get(sid,{})
            for k in v88.KINDS:
                if sid not in rows[m,k]:
                    masks[m,sid,k].add("NO_PARSED_ROW")
            for f in ("margin_arithmetic","short_arithmetic"):
                if a:
                    status=a[f]
                    arithmetic[m+"/"+f+"/"+status]+=1
                    if status not in GOOD:
                        masks[m,sid,"credit"].add("DAILY_"+f+":"+status)
            status=cross_status(a.get("current_short"),b.get("margin_short_balance"))
            counts[status]+=1
            if status=="OTHER_DIFFERENCE":
                for k in v88.KINDS:
                    masks[m,sid,k].add("CROSS_SOURCE_OTHER_DIFFERENCE")
        cross[m]=dict(counts)
    return masks,cross,dict(arithmetic)

def compare_days(old,new,oldmask,newmask,roster):
    totals={}
    for m in v88.MARKETS:
        for k in v88.KINDS:
            for cur,prev in v88.v85.PAIRS[k]:
                counts=Counter()
                for sid,market in roster.items():
                    if market!=m:
                        continue
                    x=old[m,k].get(sid,{}).get(cur)
                    y=new[m,k].get(sid,{}).get(prev)
                    status="MISSING_ENDPOINT" if x is None or y is None else "MATCH" if x==y else "DIFFERENT"
                    counts[status]+=1
                    if status!="MATCH":
                        reason="TRANSITION_"+cur+":"+status
                        oldmask[m,sid,k].add("NEXT_"+reason)
                        newmask[m,sid,k].add("PREV_"+reason)
                totals[m+"/"+cur]=dict(counts)
    return totals

def coverage(rows,masks,roster):
    raw=Counter()
    retained=Counter()
    complete=Counter()
    all_names=NAMES["credit"]+NAMES["sbl"]
    for sid,m in roster.items():
        n=0
        for k in v88.KINDS:
            r=rows[m,k].get(sid)
            if r is None:
                continue
            for f,value in zip(NAMES[k],r["values"],strict=True):
                if value is not None:
                    raw[f]+=1
                    if not masks.get((m,sid,k)):
                        retained[f]+=1
                        n+=1
        complete[m]+=int(n==len(all_names))
    return {"raw_numeric":{f:raw[f] for f in all_names},
            "retained_numeric":{f:retained[f] for f in all_names},
            "masked_numeric":{f:raw[f]-retained[f] for f in all_names},
            "all_nine_retained_by_market":dict(complete),
            "quarantined_source_stock_days":len(masks)}

def save_day(folder,day,rows,receipts,masks,cross,arithmetic,prev_ok,next_ok,roster,key,used):
    stats=coverage(rows,masks,roster)
    payload={"schema":"V89_DAILY_RESEARCH_MASK_V1","research_only":True,"report_date":day,
             "sources":receipts,"previous_reference_checked":prev_ok,"next_reference_checked":next_ok,
             "masks":[[m,s,k,sorted(reasons)] for (m,s,k),reasons in sorted(masks.items())],
             "coverage":stats,"same_date_cross_source":cross,"arithmetic":arithmetic}
    require(used+MAX_STATE+100<=OUTPUT_CAP and shutil.disk_usage(folder).free>=v88.MIN_FREE+MAX_STATE+100,
            "OUTPUT_STORAGE_GATE")
    path=folder/(day+".v51seed")
    sha=seal(path,key,payload)
    raw=v88.v85.safe_read(path,MAX_STATE+100)
    require(hashlib.sha256(raw).hexdigest()==sha and open_state(raw,key)==payload,"MASK_READBACK")
    return {"date":day,"archive_sha256":sha,"bytes":len(raw),"sources":receipts,
            "previous_reference_checked":prev_ok,"next_reference_checked":next_ok,
            **stats,"same_date_cross_source":cross,"arithmetic":arithmetic}

def audit(cal,done,loader,saver,roster):
    previous=None
    daily=[]
    links=Counter()
    pilot_twse=Counter()
    partial=0
    for i,d in enumerate(cal):
        if not any((d,m,k) in done for m in v88.MARKETS for k in v88.KINDS):
            continue
        rows,receipts=loader(d)
        if len(rows)!=4:
            partial+=1
            continue
        masks,cross,arith=daily_masks(rows,roster)
        adjacent=previous is not None and previous[0]+1==i
        if adjacent:
            counts=compare_days(previous[2],rows,previous[4],masks,roster)
            for field,c in counts.items():
                for status,n in c.items():
                    links[field+"/"+status]+=n
                    if previous[1] in v88.v84.DATES and d in v88.v84.DATES and field.startswith("twse/"):
                        pilot_twse[status]+=n
        if previous is not None:
            _,pd,pr,ps,pm,pc,pa,pp=previous
            daily.append(saver(pd,pr,ps,pm,pc,pa,pp,adjacent))
        previous=(i,d,rows,receipts,masks,cross,arith,adjacent)
    if previous is not None:
        _,d,r,s,m,c,a,p=previous
        daily.append(saver(d,r,s,m,c,a,p,False))
    return daily,dict(links),dict(pilot_twse),partial

def run(root,supplement,secret,folder):
    cal=list(v88.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal)),"CALENDAR")
    roster=v88.roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    known=v88.seeds(root,secret,roster)
    store=root/v88.STORE
    require(store.is_dir() and not _is_reparse(store),"STORE")
    key=v88.key_for(secret)
    maskkey=hmac.digest(secret,b"V89 daily history research mask v1","sha256")
    lock=store/"RUN_LOCK"
    lock.mkdir(exist_ok=False)
    try:
        done=inventory(store,cal,known)
        folder.mkdir(exist_ok=False)
        used=0
        def loader(d):
            return load_day(d,done,known,store,key,roster)
        def saver(*args):
            nonlocal used
            report=save_day(folder,*args,roster,maskkey,used)
            used+=report["bytes"]
            print("V89",report["date"],"MASKS",report["quarantined_source_stock_days"],flush=True)
            return report
        daily,links,pilot,partial=audit(cal,done,loader,saver,roster)
        require(pilot=={"MATCH":10730,"DIFFERENT":38,"MISSING_ENDPOINT":44},"V85_PILOT_PARITY")
        require(sum(len(x["sources"]) for x in daily)==4*len(daily),"SOURCE_CONSERVATION")
        total={k:Counter() for k in ("raw_numeric","retained_numeric","masked_numeric","all_nine_retained_by_market")}
        for d in daily:
            for k in total:
                total[k].update(d[k])
        result={"status":"V89_CREDIT_HISTORY_QUALITY_COMPLETE","reference_days":len(cal),
                "complete_dates":len(daily),"authenticated_sources":len(done),"partial_dates":partial,
                "reference_stock_day_slots":len(daily)*len(roster),"transition_counts":links,
                "v85_twse_transition_parity":pilot,"v85_cause_resolution_claimed":False,
                "quarantined_source_stock_days":sum(d["quarantined_source_stock_days"] for d in daily),
                **{k:dict(v) for k,v in total.items()},"daily_mask_archive_bytes":used,
                "daily":daily,"missing_neighbor_not_checked":True,
                "source_family_mask_both_endpoints":True,"cross_source_difference_mask_both_families":True,
                "cross_source_1000x_not_unit_certification":True,
                "raw_sources_modified":False,"no_missing_imputation":True,
                "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
                "target_dates_roster_verified":False,"units_independently_verified":False,
                "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
                "actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
                "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}
        v88.v84.write_json(folder/"report.json",result)
        return {k:v for k,v in result.items() if k!="daily"}
    finally:
        lock.rmdir()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.name.startswith("v89-quality-") and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,out)
    finally:
        del secret
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    print(out/"report.json")

if __name__=="__main__":
    main()
