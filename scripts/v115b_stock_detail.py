"""V115B: extend the loopback APP with verified five-session OHLC and factors."""
import argparse
import json
import math
from pathlib import Path
from http.server import ThreadingHTTPServer
from scripts import v115a_local_research_app as a

ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"stock_detail.html"
FEATURE="v113d52-week-features-20261205-110859-389.json"
SOURCE="v113d41-week-sources-20261205-054111-287"

def quote(m,s,day,source,full,scaled):
    key=m,s
    p=source["prices"]
    if key in source["affected"]:return None
    bar=p[m,"quote"].get(key) if m=="twse" else full(p[m,"full"].get(key),p[m,"regular"].get(key))
    if bar is None:return None
    a.require((bar["market"],bar["stock_id"])==key,"QUOTE_IDENTITY")
    o,h,l,c=scaled(bar)
    vol=bar["volume"]
    if type(vol) is not int or vol<=0:return None
    return {"date":day,"open":o/10000,"high":h/10000,"low":l/10000,"close":c/10000,
        "volume_shares":vol,"quote_vintage":"RECOVERED_OFFICIAL_RECEIPT",
        "volume_vintage_review":day==a.DATES[0] and m=="twse"}

def extend(snapshot,feature_groups,names,sources,full,scaled):
    a.require(len(feature_groups)==len(snapshot["groups"])==10 and len(names)==len(set(names))==15,"GROUP_SCOPE")
    total=0
    for g,fg in zip(snapshot["groups"],feature_groups,strict=True):
        m,day=g["market"],g["date"]
        a.require((fg["market"],fg["date"])==(m,day),"FEATURE_DATE")
        rows=fg["rows"]
        vectors={z["stock_id"]:z["features"] for z in rows}
        a.require(len(vectors)==len(rows)==g["cohort_rows"] and set(vectors)=={z["stock_id"] for z in g["scores"]["5"]},"FEATURE_ROSTER")
        details={}
        for sid,x in vectors.items():
            a.require(len(x)==15 and all(type(v) in (int,float) and math.isfinite(v) for v in x),"FEATURE_VECTOR")
            bars=[quote(m,sid,d,sources[d],full,scaled) for d in a.DATES if d<=day]
            details[sid]={"factors":dict(zip(names,x,strict=True)),
                "chip_source_date":fg["chip_source_date"],"bars":bars,
                "bar_dates":[d for d in a.DATES if d<=day]}
        g["details"]=details;total+=len(details)
    a.require(total==7123,"DETAIL_CONSERVATION")
    return {**snapshot,"detail_rows":total,"source_receipts_replayed":45,
        "quote_history_scope":"FIVE_SESSION_RAW_RECEIPTS_NOT_TOTAL_RETURN",
        "nov30_recovered_volume_may_differ":True}

def load(root):
    from scripts import v113d6_post_cutoff_research_inference as d
    from scripts import v113h3_restartable_daily_orchestrator as o
    snap=a.load(root)
    for q in (root,*root.parents,root/SOURCE):o.safe_dir(q)
    report=d.v.c.b.a.pinned(a.safe_path(root/FEATURE),d.FEATURE_SHA,a.LIMIT)
    groups=d.validate_report(report)
    sources=d.a.load_week(root/SOURCE)
    return extend(snap,groups,report["feature_names"],sources,d.a.full.signal_bar,d.a.w.tech.scaled_prices)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8766)
    p.add_argument("--check",action="store_true")
    z=p.parse_args();a.require(1024<=z.port<=65535,"PORT_SCOPE")
    snapshot=load(z.root.absolute());html=ASSET.read_bytes()
    a.require(0<len(html)<=256*1024,"UI_SCOPE")
    print(json.dumps({k:v for k,v in snapshot.items() if k!="groups"},ensure_ascii=False,indent=2),flush=True)
    if z.check:
        print("V115B_DETAIL_CHECK_COMPLETE",flush=True);return
    with ThreadingHTTPServer(("127.0.0.1",z.port),a.handler(snapshot,html,z.port)) as server:
        print(f"V115B http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
