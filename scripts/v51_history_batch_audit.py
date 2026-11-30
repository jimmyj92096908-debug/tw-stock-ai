"""Read-only bounded V51 batch integrity diagnostics, not release approval."""
import argparse
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3

MARKETS = ("twse", "tpex")
EXCLUDED = {"1589", "1808"}
MAX_BYTES = 100_000_000
MAX_ROWS = 100_000
FIELDS = {"market","stock_id","trade_date","open","high","low","close",
          "volume","turnover","transactions","price_change","source"}
# Diagnostic hypotheses only. A matching digest does not identify the producer.
RECIPES = [(sort, ascii_, compact) for sort in (True, False)
           for ascii_ in (True, False) for compact in (True, False)]

def digest(rows, recipe):
    sort, ascii_, compact = recipe
    return hashlib.sha256(json.dumps(rows, sort_keys=sort, ensure_ascii=ascii_,
        separators=(",", ":") if compact else None, allow_nan=False).encode("utf-8")).hexdigest()

def recipe_name(r):
    return "sort=%s,ascii=%s,compact=%s" % r

def date_shape(s):
    # Output structure, not arbitrary source strings or private values.
    if not isinstance(s,str):
        return type(s).__name__
    if len(s)>40:
        return "long_string"
    return re.sub(r"[^# /:TZ+.-]", "?", re.sub(r"[0-9]", "#", s))

def day(s):
    if not isinstance(s,str) or len(s)>40:
        raise ValueError("DATE_FORMAT")
    # Accept only explicit year-first representations. Never reinterpret a
    # time zone or non-midnight timestamp as a different trading session.
    patterns = (
        (r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[ T]00:00:00(?:\.0{1,6})?)?",0),
        (r"([0-9]{4})/([0-9]{1,2})/([0-9]{1,2})",0),
        (r"([0-9]{4})([0-9]{2})([0-9]{2})",0),
        (r"([0-9]{3})[/-]([0-9]{1,2})[/-]([0-9]{1,2})",1911),
    )
    for pattern,offset in patterns:
        match=re.fullmatch(pattern,s)
        if match:
            y,m,d=map(int,match.groups())
            try:
                parsed=date(y+offset,m,d)
            except ValueError:
                raise ValueError("DATE_INVALID") from None
            if not date(2021,11,23)<=parsed<=date(2026,11,30):
                raise ValueError("DATE_OUTSIDE_FROZEN_SCOPE")
            return parsed.isoformat()
    raise ValueError("DATE_FORMAT")

def load_batch(p, n, shapes=None, roster_kind='date'):
    if p.is_symlink() or not p.is_file() or p.stat().st_size>MAX_BYTES:
        raise ValueError("FILE_LIMIT")
    with gzip.open(p,"rb") as f:
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("DECOMPRESS_LIMIT")
    obj=json.loads(raw.decode("utf-8-sig"))
    if (not isinstance(obj,dict) or type(obj.get("batch")) is not int or obj["batch"]!=n
        or obj.get("research_only") is not True
        or not isinstance(obj.get("rows"),list) or not 1<=len(obj["rows"])<=MAX_ROWS
        or not isinstance(obj.get("rows_sha256"),str)
        or not re.fullmatch(r"[a-f0-9]{64}",obj["rows_sha256"])):
        raise ValueError("BATCH_SCHEMA")
    roster=obj.get("selected")
    if not isinstance(roster,dict) or set(roster)!=set(MARKETS):
        raise ValueError("ROSTER_SCHEMA")
    selected={}
    if shapes is not None:
        for r in obj["rows"]:
            if isinstance(r,dict):
                shapes["row:"+date_shape(r.get("trade_date"))]+=1
    # Collect both roster structures before attempting conversion.
    if shapes is not None:
        for market,days in roster.items():
            if isinstance(days,list) and len(days)<=1000:
                for value in days:
                    shapes["roster:"+market+":"+date_shape(value)]+=1
    for market,days in roster.items():
        if not isinstance(days,list) or len(days)>1000:
            raise ValueError("ROSTER_LIMIT")
        if roster_kind=="issuer":
            if any(not isinstance(code,str) or not re.fullmatch(r"[0-9]{4}",code) for code in days):
                raise ValueError("ISSUER_ROSTER_FORMAT")
            selected[market]=set(days)
            if len(selected[market])!=len(days):
                raise ValueError("DUPLICATE_ROSTER_ISSUER")
        elif roster_kind=="date":
            selected[market]=set(map(day,days))
            if len(selected[market])!=len(days):
                raise ValueError("DUPLICATE_ROSTER_DATE")
        else:
            raise ValueError("ROSTER_KIND")
    return obj,selected

def canonical_bar(r,selected,roster_kind='date'):
    if not isinstance(r,dict) or set(r)!=FIELDS:
        raise ValueError("ROW_SCHEMA")
    m,s,d=r["market"],r["stock_id"],day(r["trade_date"])
    if (m not in MARKETS or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s)
        or (s if roster_kind=="issuer" else d) not in selected[m]):
        raise ValueError("ROW_IDENTITY_OR_ROSTER")
    if s.startswith("0") or s in EXCLUDED:
        return None
    if not isinstance(r["source"],str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",r["source"]):
        raise ValueError("SOURCE_LABEL")
    vals=[]
    for k in ("open","high","low","close"):
        v=r[k]
        if not isinstance(v,str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,12})?",v):
            raise ValueError("PRICE_FORMAT")
        x=Decimal(v)*10000
        if not 0<x<=10**12 or x!=x.to_integral_value():
            raise ValueError("PRICE_PRECISION")
        vals.append(int(x))
    o,h,l,c=vals
    v=r["volume"]
    if not l<=min(o,c)<=max(o,c)<=h or type(v) is not int or not 0<=v<=2**53-1:
        raise ValueError("OHLCV_RANGE")
    return m,s,d,",".join(map(str,(*vals,v))),r["source"]

def audit(root, expected=48, progress=False, roster_kind="date", archive_dir=None, archive_key=None, calendar=None, gap_triage=False, freeze_gap_queue=False, save_research_snapshot=False):
    if roster_kind not in ("date","issuer"):
        raise ValueError("ROSTER_KIND")
    if not 1<=expected<=48:
        raise ValueError("EXPECTED_BATCH_LIMIT")
    root=Path(root)
    counts=Counter()
    failures=Counter()
    row_errors=Counter()
    outside_dates=Counter()
    bad_price_shapes=Counter()
    labels=Counter()
    shapes=Counter()
    common=set(RECIPES)
    expected_roster=defaultdict(set)
    db=sqlite3.connect(":memory:")
    db.execute("CREATE TABLE bars(m TEXT,s TEXT,d TEXT,signature TEXT,conflict INT DEFAULT 0,PRIMARY KEY(m,s,d)) WITHOUT ROWID")
    try:
        for n in range(1,expected+1):
            p=root/f"v51-history-batch-{n}.raw.json.gz"
            try:
                obj,selected=load_batch(p,n,shapes,roster_kind)
                counts["readable_batches"]+=1
                rows=obj["rows"]
                counts["rows_in_readable_batches"]+=len(rows)
                # Try surviving recipes first; if none match, diagnose all.
                matches={r for r in common if digest(rows,r)==obj["rows_sha256"]}
                if not matches:
                    matches={r for r in RECIPES if digest(rows,r)==obj["rows_sha256"]}
                if not matches:
                    raise ValueError("NO_DIAGNOSTIC_HASH_MATCH")
                common &= matches
                counts["digest_matched_batches"]+=1
                local_observed=defaultdict(set)
                for m in MARKETS:
                    eligible={x for x in selected[m] if roster_kind=="date" or (not x.startswith("0") and x not in EXCLUDED)}
                    counts["selected_roster_occurrences"]+=len(selected[m])
                    counts["excluded_roster_occurrences"]+=len(selected[m])-len(eligible)
                    counts["overlapping_selected_roster_occurrences"]+=len(expected_roster[m]&eligible)
                    expected_roster[m].update(eligible)
                for r in rows:
                    try:
                        bar=canonical_bar(r,selected,roster_kind)
                        if bar is None:
                            counts["excluded_rows"]+=1
                            continue
                        m,s,d,signature,source=bar
                        labels[m+":"+source]+=1
                        local_observed[m].add(s if roster_kind=='issuer' else d)
                        counts["valid_candidate_occurrences"]+=1
                        old=db.execute("SELECT signature FROM bars WHERE m=? AND s=? AND d=?",(m,s,d)).fetchone()
                        if old is None:
                            db.execute("INSERT INTO bars(m,s,d,signature) VALUES(?,?,?,?)",(m,s,d,signature))
                        else:
                            counts["duplicate_occurrences"]+=1
                            if old[0]!=signature:
                                counts["conflicting_occurrences"]+=1
                                db.execute("UPDATE bars SET conflict=1 WHERE m=? AND s=? AND d=?",(m,s,d))
                    except (ValueError,InvalidOperation,TypeError) as e:
                        if str(e)=="DATE_OUTSIDE_FROZEN_SCOPE" and isinstance(r,dict):
                            value=r.get("trade_date")
                            if isinstance(value,str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
                                outside_dates[value]+=1
                        if str(e)=="PRICE_FORMAT" and isinstance(r,dict):
                            for field in ("open","high","low","close"):
                                value=r.get(field)
                                if not isinstance(value,str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,12})?",value):
                                    kind=("missing_marker" if value is None or isinstance(value,str) and value.strip().lower() in ("","none","null","nan","--","---")
                                          else "scientific_notation" if isinstance(value,str) and re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?[eE][+-]?[0-9]+",value)
                                          else date_shape(value))
                                    bad_price_shapes[field+":"+kind]+=1
                        row_errors[str(e) if str(e) in {"ROW_SCHEMA","ROW_IDENTITY_OR_ROSTER","SOURCE_LABEL","PRICE_FORMAT","PRICE_PRECISION","OHLCV_RANGE","DATE_FORMAT","DATE_INVALID","DATE_OUTSIDE_FROZEN_SCOPE"} else "ROW_VALUE_ERROR"]+=1
                for m in MARKETS:
                    eligible={x for x in selected[m] if roster_kind=="date" or (not x.startswith("0") and x not in EXCLUDED)}
                    counts["batch_roster_entries_without_valid_bar"]+=len(eligible-local_observed[m])
                db.commit()
            except (ValueError,OSError,EOFError,TypeError,KeyError) as e:
                counts["blocked_batches"]+=1
                failures[str(e) if str(e) in {"FILE_LIMIT","DECOMPRESS_LIMIT","BATCH_SCHEMA","ROSTER_SCHEMA","ROSTER_LIMIT","DUPLICATE_ROSTER_DATE","DUPLICATE_ROSTER_ISSUER","ISSUER_ROSTER_FORMAT","ROSTER_KIND","DATE_FORMAT","DATE_INVALID","DATE_OUTSIDE_FROZEN_SCOPE","NO_DIAGNOSTIC_HASH_MATCH"} else type(e).__name__]+=1
            if progress:
                print(f"V51 AUDIT {n}/{expected} matched={counts['digest_matched_batches']} candidates={counts['valid_candidate_occurrences']}",flush=True)
        markets={}
        roster_col="s" if roster_kind=="issuer" else "d"
        roster_name="selected_issuers" if roster_kind=="issuer" else "selected_dates"
        missing_name=roster_name+"_without_valid_candidate"
        for m in MARKETS:
            totals=db.execute("SELECT COUNT(*),COUNT(DISTINCT d),COUNT(DISTINCT s),MIN(d),MAX(d) FROM bars WHERE m=? AND conflict=0",(m,)).fetchone()
            markets[m]={"unique_nonconflicting_candidates":totals[0],"observed_dates":totals[1],"issuer_codes":totals[2],"start":totals[3],"end":totals[4],
                roster_name:len(expected_roster[m]),missing_name:len(expected_roster[m]-{x[0] for x in db.execute("SELECT DISTINCT "+roster_col+" FROM bars WHERE m=? AND conflict=0",(m,))}),
                "quarantined_conflicting_keys":db.execute("SELECT COUNT(*) FROM bars WHERE m=? AND conflict=1",(m,)).fetchone()[0],
                "rows_by_year":dict(db.execute("SELECT substr(d,1,4),COUNT(*) FROM bars WHERE m=? AND conflict=0 GROUP BY 1",(m,)))}
        archive_report=None
        if archive_dir is not None:
            if roster_kind!="issuer" or counts["digest_matched_batches"]!=expected or not common or not archive_key:
                archive_report={"status":"V51_BASELINE_OR_KEY_REQUIRED"}
            else:
                from scripts.v51_archive_reconcile import reconcile
                archive_report=reconcile(db,archive_dir,archive_key,expected_roster["twse"],calendar=calendar,full_roster=expected_roster,gap_cache_root=root if gap_triage else None,freeze_gap_queue=freeze_gap_queue,snapshot_root=root if save_research_snapshot else None)
        return {"status":"V51_DIAGNOSTIC_COMPLETE" if counts["digest_matched_batches"]==expected and common and not row_errors and not counts["conflicting_occurrences"] and not counts["batch_roster_entries_without_valid_bar"] and all(not x[missing_name] for x in markets.values()) else "V51_DIAGNOSTIC_REVIEW_REQUIRED",
            "expected_batches":expected,"selected_roster_kind":roster_kind,"counts":dict(counts),"batch_errors":dict(failures),"row_errors":dict(row_errors),
            "common_matching_hash_recipes":sorted(map(recipe_name,common)) if counts["digest_matched_batches"] else [],
            "archive_reconciliation":archive_report,"outside_scope_iso_dates":dict(outside_dates.most_common(30)),"bad_price_field_shapes":dict(bad_price_shapes.most_common(30)),
            "producer_hash_recipe_verified":False,"date_format_shapes":dict(shapes.most_common(30)),"source_labels":dict(labels),"markets":markets,
            "listing_membership_verified":False,"volume_basis_verified":False,"independent_date_verified":False,
            "historical_calendar_coverage_verified":False,"corporate_action_coverage_verified":False,
            "approved_training_rows":0,"approved_execution_rows":0,"approved_total_return_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}
    finally:
        db.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--roster-kind",choices=("date","issuer"),required=True)
    p.add_argument("--archive-dir",type=Path)
    p.add_argument("--vault",type=Path)
    p.add_argument("--calendar-supplement",type=Path)
    p.add_argument("--gap-cache-triage",action="store_true")
    p.add_argument('--freeze-gap-queue',action='store_true')
    p.add_argument('--save-research-snapshot',action='store_true')
    args=p.parse_args()
    if args.save_research_snapshot and not args.calendar_supplement:
        p.error('Snapshot requires frozen calendar and authenticated archives')
    if args.freeze_gap_queue and not args.gap_cache_triage:
        p.error('Queue requires gap-cache triage')
    if args.gap_cache_triage and not args.calendar_supplement:
        p.error("Gap triage requires frozen calendar and authenticated archives")
    if bool(args.archive_dir)!=bool(args.vault):
        p.error("--archive-dir and --vault must be supplied together")
    calendar=None
    if args.calendar_supplement:
        if args.roster_kind!="issuer" or not args.archive_dir or not args.vault:
            p.error("Calendar depth requires issuer roster and authenticated archives")
        from scripts.v51_issuer_depth import load_frozen_calendar
        calendar=load_frozen_calendar(args.root,args.calendar_supplement)
    key=None
    if args.vault:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        try:
            key=load_archive_key_hex(args.vault)
        except Exception:
            raise SystemExit("EXISTING_VAULT_UNLOCK_FAILED") from None
    try:
        print("=== V51 BATCH CONTENT AUDIT ===")
        print(json.dumps(audit(args.root,progress=True,roster_kind=args.roster_kind,archive_dir=args.archive_dir,archive_key=key,calendar=calendar,gap_triage=args.gap_cache_triage,freeze_gap_queue=args.freeze_gap_queue,save_research_snapshot=args.save_research_snapshot),indent=2,allow_nan=False))
    finally:
        del key
