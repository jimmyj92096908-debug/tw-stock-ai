"""V111A: market-keyed research catalog, comparable rank conventions, no stock/model admission."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
import shutil
from scripts import v110_tpex_benchmark_relative as o
from scripts import v110_sector_membership_event_pilot as g

p=o.p
n=o.n
require=o.require
RELATIVE_SHA="5e00844f5ea10ce79465668926ca1af8ceab19bc7dcd1b853a49474c4ff6bb0e"
WINDOWS=("20","60","120")

def pinned(path,sha,limit):
    require(path.is_file() and not p._is_reparse(path),"INPUT_SCOPE")
    raw=p.read_bounded(path,limit)
    require(p.sha(raw)==sha,"INPUT_SHA")
    return o.a.decode(raw)

def numeric(value):
    if value is None:return None
    require(not isinstance(value,bool),"NUMERIC_TYPE")
    x=Decimal(str(value))
    require(x.is_finite(),"NUMERIC_FINITE")
    return format(x,"f")

def indexed(rows,market):
    result={}
    for r in rows:
        key=(r["date"],r["sector_label"])
        require(key not in result and r["market"]==market and r["model_admitted"] is False
            and r["historical_available_at"] is None and set(r["windows"])==set(WINDOWS),"ROW_SCOPE")
        result[key]=r
    return result

def combine(tw,tp,relative,cal):
    require(cal==sorted(set(cal)) and bool(cal),"CALENDAR")
    t=indexed(tw,"twse");q=indexed(tp,"tpex");v=indexed(relative,"tpex")
    require(set(q)==set(v),"TPEX_KEY_PARITY")
    require(all({d for d,s in x}==set(cal) for x in (t,q)),"MARKET_CALENDAR")
    out=[]
    for market,source in (("twse",t),("tpex",q)):
        for (day,label),r in sorted(source.items()):
            is_tw=market=="twse"
            extra=None if is_tw else v[day,label]
            if extra is not None:
                require(r["source_sha256"]==extra["source_sha256"],"SOURCE_PARITY")
            close=Decimal(r["close"] if is_tw else r["price_close"])
            require(close.is_finite() and close>0,"CLOSE")
            windows={}
            for w in WINDOWS:
                a=r["windows"][w]
                b=None if is_tw else extra["windows"][w]
                if not is_tw:require((a is None)==(b is None),"WINDOW_PARITY")
                if a is None:
                    windows[w]=None
                    continue
                if is_tw:
                    windows[w]={"price_return_percent":a["sector_return_percent"],
                        "market_price_return_percent":a["market_return_percent"],
                        "price_relative_return_percent":a["relative_return_percent"],
                        "relative_direction":a["relative_direction"],"price_above_ma":a["above_ma"],
                        "total_return_percent":None}
                else:
                    require(a["start_date"]==b["start_date"] and a["price"]["return_percent"]==
                        b["sector_price_return_percent"] and b["total_return_relative_percent"] is None,"VALUE_PARITY")
                    windows[w]={"price_return_percent":b["sector_price_return_percent"],
                        "market_price_return_percent":b["otc_price_return_percent"],
                        "price_relative_return_percent":b["price_relative_return_percent"],
                        "relative_direction":b["relative_direction"],"price_above_ma":a["price"]["above_ma"],
                        "total_return_percent":a["total_return"]["return_percent"]}
            for w in windows.values():
                if w is not None:
                    for k in ("price_return_percent","market_price_return_percent","price_relative_return_percent","total_return_percent"):
                        w[k]=numeric(w[k])
            out.append({"market":market,"date":day,"sector_label":label,
                "benchmark_code":"TAIEX" if is_tw else "OTC","price_close":format(close,"f"),
                "total_return_close":None if is_tw else r["total_return_close"],
                "windows":windows,"rank_excluded_aggregate":r["rank_excluded_aggregate"],
                "native_price_rank_score":numeric(r["equal_weight_rank_score"] if is_tw else r["price_rank_score"]),
                "native_price_rank_change_5_sessions":numeric(r["rank_score_change_5_sessions"] if is_tw else r["price_rank_change_5_sessions"]),
                "native_total_return_rank_score":None if is_tw else numeric(r["total_return_rank_score"]),
                "native_rank_method":"TWSE_MID_CDF_RELATIVE_ROUNDED" if is_tw else "TPEX_ENDPOINT_MIDRANK_EXACT",
                "source_sha256":r["source_sha256"],"historical_available_at":None,
                "historical_sector_membership_verified":False,"model_admitted":False})
    return sorted(out,key=lambda r:(r["market"],r["date"],r["sector_label"]))

def harmonize(rows,cal):
    """Exact price growth ranks within each market; no cross-market peer pooling."""
    pos={d:i for i,d in enumerate(cal)}
    prices={(r["market"],r["date"],r["sector_label"]):Fraction(Decimal(r["price_close"])) for r in rows}
    require(len(prices)==len(rows),"DUPLICATE_KEY")
    daily=defaultdict(dict)
    for r in rows:
        m,d,s=r["market"],r["date"],r["sector_label"]
        i=pos[d]
        r.update(common_price_rank_score=None,common_price_rank_change_5_sessions=None,
            common_peer_count=None)
        if r["rank_excluded_aggregate"] or any(r["windows"][w] is None for w in WINDOWS):continue
        scores={}
        for w in WINDOWS:
            j=i-int(w)
            require(j>=0 and all((m,cal[k],s) in prices for k in range(j,i+1)),"RANK_WINDOW")
            scores[w]=prices[m,d,s]/prices[m,cal[j],s]-1
        daily[m,d][s]=(r,scores)
    counts=Counter();changes=Counter()
    for m in ("twse","tpex"):
        history={}
        for i,d in enumerate(cal):
            peers=daily[m,d]
            roster=tuple(sorted(peers))
            if len(roster)<10:
                history[i]=(roster,{})
                continue
            pct={w:n.percentile({s:peers[s][1][w] for s in roster}) for w in WINDOWS}
            scores={s:sum((pct[w][s] for w in WINDOWS),Fraction(0))/3 for s in roster}
            history[i]=(roster,scores)
            stable=i>=5 and all(history[k][0]==roster and bool(history[k][1]) for k in range(i-5,i+1))
            for s in roster:
                r=peers[s][0]
                r["common_peer_count"]=len(roster)
                r["common_price_rank_score"]=n.display(scores[s])
                counts[m]+=1
                if stable:
                    r["common_price_rank_change_5_sessions"]=n.display(scores[s]-history[i-5][1][s])
                    changes[m]+=1
    return dict(counts),dict(changes)

def event_links(tw,rows):
    lookup={(r["date"],r["sector_label"]):r for r in rows if r["market"]=="twse"}
    result=[]
    for e in g.link(tw):
        r=lookup[e["date"],e["sector_label_candidate"]]
        require(e["stock_id"]!="1589" and e["index_source_sha256"]==r["source_sha256"],"EVENT_PARITY")
        result.append({**e,"market":"twse","common_price_rank_score":r["common_price_rank_score"],
            "common_price_rank_change_5_sessions":r["common_price_rank_change_5_sessions"]})
    return result

def run(root,archive,values,momentum,relative,dual):
    root,archive,values,momentum,relative,dual=map(lambda q:Path(q).absolute(),
        (root,archive,values,momentum,relative,dual))
    require(root.is_dir() and not p._is_reparse(root)
        and all(q.parent==root and not p._is_reparse(q) for q in (archive,values,momentum,relative,dual)),"PRIVATE_SCOPE")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_DISK")
    t=g.gate(archive)
    q=pinned(momentum,o.MOMENTUM_SHA,96*1024*1024)
    v=pinned(relative,RELATIVE_SHA,64*1024*1024)
    replay=o.run(root,values,momentum,dual)
    require(replay==v,"V110O_REPLAY_PARITY")
    cal=sorted({r["date"] for r in t["rows"]})
    require(len(cal)==1216 and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","WINDOW")
    rows=combine(t["rows"],q["rows"],v["rows"],cal)
    ranked,changes=harmonize(rows,cal)
    links=event_links(t["rows"],rows)
    markets=dict(Counter(r["market"] for r in rows))
    require(markets=={"twse":38580,"tpex":25619} and ranked=={"twse":33404,"tpex":21735}
        and changes=={"twse":32969,"tpex":21455} and len(links)==94,"CATALOG_COUNTS")
    require(all(r["model_admitted"] is False and r["historical_available_at"] is None for r in rows+links),"ADMISSION")
    return {"status":"V111A_DUAL_SECTOR_CATALOG_RESEARCH_COMPLETE",
        "twse_archive_sha256":g.ARCHIVE_SHA,"tpex_momentum_sha256":o.MOMENTUM_SHA,
        "tpex_relative_sha256":RELATIVE_SHA,"dual_market_sha256":o.a.PARENT_SHA,
        "reference_sessions":len(cal),"factor_rows":len(rows),"market_rows":markets,
        "common_ranked_rows":ranked,"common_rotation_rows":changes,
        "common_rank_policy":"exact price growth, same-market complete 20/60/120 peers, min 10, endpoint midrank, equal windows",
        "common_rotation_policy":"identical eligible peer roster throughout six consecutive sessions",
        "native_ranks_preserved":True,"cross_market_rank_pooling":False,"cross_market_label_aliasing":False,
        "event_candidate_rows":len(links),"event_stock_count":len({r["stock_id"] for r in links}),
        "full_stock_membership_verified":False,"historical_availability_verified":False,
        "historical_sector_membership_verified":False,"current_eligible_roster_verified":False,
        "benchmark_total_return_verified":False,"independent_tpex_benchmark_crosscheck":False,
        "event_source_document_bytes_locally_verified":False,
        "rows":rows,"event_links":links,**{k:0 for k in n.ZERO_FIELDS},
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    names=("root","archive","values","momentum","relative","dual","output")
    for key in names:ap.add_argument("--"+key,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(*(getattr(x,k) for k in names[:-1]))
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"]),"event_links":len(r["event_links"])},
        ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)

if __name__=="__main__":main()
