"""In-memory reconciliation of authenticated TWSE archives with V51 OHLCV."""
from collections import Counter
from datetime import date
from pathlib import Path
import re
import os
import stat

from scripts.twse_archive_backtest_input_audit import (
    _valid_bar, _scaled_exact, SOURCE, EXCLUDED, load_verified_research_slice
)

def _is_reparse(path):
    info=path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info,"st_file_attributes",0) & getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))

def discover_archives(root):
    """Scan only the supplied archive subtree, without symlinks or junctions."""
    paths=[]
    scanned=0
    def failed(_):
        raise ValueError("ARCHIVE_SCAN_ERROR")
    for folder,dirs,names in os.walk(root,followlinks=False,onerror=failed):
        scanned+=1
        if scanned>1000 or len(Path(folder).relative_to(root).parts)>8:
            raise ValueError("ARCHIVE_SCAN_LIMIT")
        dirs[:]=sorted(d for d in dirs if not _is_reparse(Path(folder)/d))
        for name in sorted(names):
            p=Path(folder)/name
            if p.suffix.lower()==".twseenc" and not _is_reparse(p) and p.is_file():
                paths.append(p)
                if len(paths)>64:
                    raise ValueError("ARCHIVE_SCAN_LIMIT")
    return sorted(paths)

def reconcile(db, archive_dir, key, issuer_roster, expected_archives=28, calendar=None, full_roster=None, gap_cache_root=None, freeze_gap_queue=False, snapshot_root=None):
    counts=Counter()
    root=Path(archive_dir)
    if not root.is_dir() or _is_reparse(root):
        return {"status":"ARCHIVE_DIRECTORY_UNAVAILABLE","approved_training_rows":0}
    # Exact archive subtree only; preserve the expected-count safety gate.
    try:
        paths=discover_archives(root)
    except (OSError,ValueError):
        return {"status":"ARCHIVE_DISCOVERY_BLOCKED","approved_training_rows":0}
    counts["archives_found"]=len(paths)
    if len(paths)!=expected_archives or not 1<=expected_archives<=64:
        return {"status":"ARCHIVE_COUNT_REVIEW","counts":dict(counts),"approved_training_rows":0}
    db.execute("CREATE TEMP TABLE archive_bars(m TEXT,s TEXT,d TEXT,signature TEXT,conflict INT DEFAULT 0,PRIMARY KEY(m,s,d)) WITHOUT ROWID")
    for p in paths:
        try:
            if _is_reparse(p) or not p.is_file() or p.stat().st_size>100_000_000:
                raise ValueError("File bound")
            rows=load_verified_research_slice(p,hex_key=key,max_rows=50_000)
        except Exception:
            counts["archive_errors"]+=1
            continue
        counts["authenticated_archives"]+=1
        for r in rows:
            counts["raw_archive_rows"]+=1
            s,d=r.get("stock_id"),r.get("trade_date")
            if (r.get("market")!="twse" or r.get("source")!=SOURCE or
                not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s) or type(d) is not date):
                counts["invalid_identity"]+=1
                continue
            if s in EXCLUDED:
                counts["excluded_rows"]+=1
                continue
            if s not in issuer_roster:
                counts["outside_v51_issuer_roster"]+=1
                continue
            if not date(2021,11,23)<=d<=date(2026,11,30):
                counts["outside_frozen_dates"]+=1
                continue
            if not _valid_bar(r) or not _scaled_exact(r) or r["volume"]>2**53-1:
                counts["invalid_ohlcv"]+=1
                continue
            signature=",".join(map(str,(*(int(r[k]*10000) for k in ("open","high","low","close")),r["volume"])))
            ident=("twse",s,d.isoformat())
            old=db.execute("SELECT signature FROM archive_bars WHERE m=? AND s=? AND d=?",ident).fetchone()
            if old is None:
                db.execute("INSERT INTO archive_bars(m,s,d,signature) VALUES(?,?,?,?)",(*ident,signature))
            else:
                counts["archive_duplicate_occurrences"]+=1
                if old[0]!=signature:
                    counts["archive_conflicting_occurrences"]+=1
                    db.execute("UPDATE archive_bars SET conflict=1 WHERE m=? AND s=? AND d=?",ident)
        db.commit()
    join=" FROM archive_bars a JOIN bars b USING(m,s,d) "
    def n(query):
        return db.execute(query).fetchone()[0]
    counts["archive_unique_keys"]=n("SELECT COUNT(*) FROM archive_bars")
    counts["archive_internal_conflict_keys"]=n("SELECT COUNT(*) FROM archive_bars WHERE conflict=1")
    counts["overlap_keys"]=n("SELECT COUNT(*)"+join)
    counts["matching_overlap_keys"]=n("SELECT COUNT(*)"+join+"WHERE a.conflict=0 AND b.conflict=0 AND a.signature=b.signature")
    counts["different_ohlcv_overlap_keys"]=n("SELECT COUNT(*)"+join+"WHERE a.conflict=0 AND b.conflict=0 AND a.signature<>b.signature")
    counts["prequarantined_overlap_keys"]=n("SELECT COUNT(*)"+join+"WHERE a.conflict=1 OR b.conflict=1")
    counts["archive_only_nonconflicting_keys"]=n("SELECT COUNT(*) FROM archive_bars a LEFT JOIN bars b USING(m,s,d) WHERE a.conflict=0 AND b.m IS NULL")
    # Neither side of a conflict enters the combined candidate population.
    combined="""WITH combined AS (
        SELECT b.m,b.s,b.d FROM bars b LEFT JOIN archive_bars a USING(m,s,d)
        WHERE b.conflict=0 AND (a.m IS NULL OR (a.conflict=0 AND a.signature=b.signature))
        UNION ALL
        SELECT a.m,a.s,a.d FROM archive_bars a LEFT JOIN bars b USING(m,s,d)
        WHERE a.conflict=0 AND b.m IS NULL
    ) """
    markets={}
    for market in ("twse","tpex"):
        row=db.execute(combined+"SELECT COUNT(*),COUNT(DISTINCT d),COUNT(DISTINCT s),MIN(d),MAX(d) FROM combined WHERE m=?",(market,)).fetchone()
        markets[market]={"unique_nonconflicting_candidates":row[0],"observed_dates":row[1],"issuer_codes":row[2],"start":row[3],"end":row[4],
            "rows_by_year":dict(db.execute(combined+"SELECT substr(d,1,4),COUNT(*) FROM combined WHERE m=? GROUP BY 1",(market,)))}
    review=any(counts[k] for k in ("archive_errors","invalid_identity","outside_frozen_dates","invalid_ohlcv","archive_internal_conflict_keys","different_ohlcv_overlap_keys","prequarantined_overlap_keys"))
    depth=None
    gap_triage=None
    snapshot=None
    if calendar is not None:
        if review or counts["authenticated_archives"]!=expected_archives or full_roster is None:
            depth={"status":"ARCHIVE_BASELINE_REVIEW_REQUIRED"}
        else:
            from scripts.v51_issuer_depth import summarize_depth
            gap_keys={} if gap_cache_root is not None or snapshot_root is not None else None
            depth=summarize_depth(db.execute(combined+"SELECT m,s,d FROM combined ORDER BY m,s,d"),calendar,full_roster,gap_keys)
            if gap_keys is not None and depth["status"]=="ISSUER_DEPTH_DIAGNOSTIC_COMPLETE":
                expected=sum(x["internal_unobserved_slots"]+x["after_last_observed_slots"] for x in depth["markets"].values())
                if expected!=sum(map(len,gap_keys.values())):
                    raise ValueError("GAP_KEY_CONSERVATION")
                if gap_cache_root is not None:
                    from scripts.v51_gap_cache_triage import classify
                    gap_triage=classify(gap_keys,gap_cache_root)
                    from scripts.v51_monthly_gap_review import review as monthly_review
                    gap_triage['monthly_cache_review']=monthly_review(gap_keys,gap_cache_root)
                    if freeze_gap_queue:
                        from scripts.v51_gap_queue import freeze
                        gap_triage["frozen_gap_queue"]=freeze(gap_cache_root,gap_keys,calendar,markets)
                if snapshot_root is not None:
                    from scripts.v51_research_snapshot import save
                    # Same reconciliation predicates, with OHLCV signature retained.
                    sql="""SELECT b.m,b.s,b.d,b.signature FROM bars b LEFT JOIN archive_bars a USING(m,s,d)
                    WHERE b.conflict=0 AND (a.m IS NULL OR (a.conflict=0 AND a.signature=b.signature))
                    UNION ALL
                    SELECT a.m,a.s,a.d,a.signature FROM archive_bars a LEFT JOIN bars b USING(m,s,d)
                    WHERE a.conflict=0 AND b.m IS NULL ORDER BY 1,2,3"""
                    snapshot=save(snapshot_root,key,db.execute(sql),calendar,gap_keys)
    return {"research_snapshot":snapshot,"issuer_depth":depth,"gap_cache_triage":gap_triage,"status":"ARCHIVE_OVERLAP_REVIEW_REQUIRED" if review else "ARCHIVE_OVERLAP_DIAGNOSTIC_COMPLETE",
        "counts":dict(counts),"combined_markets":markets,"comparison_fields":"OHLCV_ONLY",
        "current_listing_verified":False,"volume_basis_verified":False,"approved_training_rows":0,"model_release":"BLOCKED"}
