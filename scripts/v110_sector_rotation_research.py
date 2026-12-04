"""Descriptive industry rotation ranks on a pinned partial history, not a trading rule."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
from scripts import v110_sector_relative_strength as c

p=c.p
require=p.require
PARENT_SHA="9bbb6b09e9f65efb6c5fa365684d70485f1d7f4ec4cc6bc321fed00fb3364bad"
EXCLUDED={"化學生技醫療類指數","化學生技醫療類股指數","電子類指數","電子類股指數"}
WINDOWS=tuple(map(str,c.WINDOWS))
MIN_PEERS=10

def gate(path):
    raw=p.read_bounded(path,c.a.e.c.MAX)
    require(p.sha(raw)==PARENT_SHA,"V110C_PARENT_SHA")
    r=c.b.decode(raw)
    require(r["status"]=="V110C_SECTOR_RELATIVE_STRENGTH_RESEARCH_COMPLETE"
        and r["history_report_sha256"]==c.PARENT_SHA and r["parent_report_sha256"]==c.a.PARENT_SHA
        and r["pilot_report_sha256"]==c.b.PILOT_SHA and r["calendar_sha256"]==c.a.e.b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["reference_sessions"]==1216 and r["replayed_dates"]==147
        and r["sector_candidate_rows"]==len(r["rows"])==4271 and r["relative_factor_candidates"]==6815
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def ranks(values):
    if len(values)<MIN_PEERS:return {}
    n=len(values)
    return {k:round(100*(sum(y<x for y in values.values())+.5*sum(y==x for y in values.values()))/n,6)
        for k,x in values.items()}

def state(w):
    if any(w[k] is None for k in ("20","60")):return "INSUFFICIENT"
    x,y=w["20"],w["60"]
    lead=all(z["relative_direction"]=="OUTPERFORM" for z in (x,y))
    lag=all(z["relative_direction"]=="UNDERPERFORM" for z in (x,y))
    if lead and all(z["positive_absolute_return"] and z["above_ma"] for z in (x,y)):
        return "TREND_LEADER"
    if lead and x["sector_return_percent"]<0:return "RELATIVE_DEFENSIVE"
    if lag and not x["above_ma"] and not y["above_ma"]:return "TREND_LAGGARD"
    if x["relative_direction"]=="OUTPERFORM" and y["relative_direction"]=="UNDERPERFORM":return "SHORT_TERM_IMPROVEMENT"
    if x["relative_direction"]=="UNDERPERFORM" and y["relative_direction"]=="OUTPERFORM":return "SHORT_TERM_WEAKENING"
    return "MIXED"

def integrate(cal,rows):
    require(list(cal)==sorted(set(cal)),"CALENDAR")
    daily=defaultdict(dict);seen=set()
    for r in rows:
        day,k=r["date"],r["sector_label"]
        require(day in cal and k in c.a.LABELS and (day,k) not in seen
            and r["model_admitted"] is False and r["historical_available_at"] is None
            and set(r["windows"])==set(WINDOWS),"ROW_SCOPE")
        seen.add((day,k));daily[day][k]=r
    out=[];hist={}
    for j,day in enumerate(cal):
        group=daily.get(day,{})
        # Use a common complete 20/60/120 peer set; keep partial-window states separately.
        peers={k:r for k,r in group.items() if k not in EXCLUDED and all(r["windows"][w] is not None for w in WINDOWS)}
        cohort=tuple(sorted(peers))
        ranked={w:ranks({k:r["windows"][w]["relative_return_percent"] for k,r in peers.items()}) for w in WINDOWS}
        scores={k:round(sum(ranked[w][k] for w in WINDOWS)/3,6) for k in cohort} if ranked["20"] else {}
        hist[j]=(cohort,scores)
        for k,r in sorted(group.items()):
            w=r["windows"];score=scores.get(k);delta=None
            if score is not None and j>=5 and all(hist[i][0]==cohort and k in hist[i][1] for i in range(j-5,j+1)):
                delta=round(score-hist[j-5][1][k],6)
            out.append({"date":day,"sector_label":k,"state":state(w),
                "long_window_outperform":None if w["120"] is None else w["120"]["relative_direction"]=="OUTPERFORM",
                "rank_excluded_aggregate":k in EXCLUDED,"peer_count":len(cohort),
                "percentiles":{z:ranked[z].get(k) for z in WINDOWS},
                "equal_weight_rank_score":score,"rank_score_change_5_sessions":delta,
                "historical_available_at":None,"model_admitted":False})
    require(len(out)==len(rows),"ROW_CONSERVATION")
    return out

def run(root,parent,pilot,history,relative,supplement):
    root,parent,pilot,history,relative,supplement=map(lambda x:Path(x).absolute(),(root,parent,pilot,history,relative,supplement))
    require(root==relative.parent and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,*root.parents)),"PRIVATE_SCOPE")
    r=gate(relative)
    require(c.run(root,parent,pilot,history,supplement)==r,"PARENT_REPLAY_PARITY")
    cal,src=c.a.e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    rows=integrate(cal,r["rows"]);ranked=[x for x in rows if x["equal_weight_rank_score"] is not None]
    require(len(rows)==4271 and len(ranked)==700 and len({x["date"] for x in ranked})==25,"RANK_COUNTS")
    latest=max(x["date"] for x in ranked)
    return {"status":"V110D_SECTOR_ROTATION_RESEARCH_COMPLETE","relative_report_sha256":PARENT_SHA,
        "history_report_sha256":c.PARENT_SHA,"calendar_sha256":r["calendar_sha256"],"calendar_supplement_directory":src,
        "reference_sessions":len(cal),"replayed_dates":147,"sector_candidate_rows":len(rows),
        "ranked_rows":len(ranked),"ranked_dates":len({x["date"] for x in ranked}),
        "state_counts":dict(Counter(x["state"] for x in rows)),
        "rank_change_rows":sum(x["rank_score_change_5_sessions"] is not None for x in rows),
        "latest_rank_date":latest,"latest_ranks":sorted((x for x in ranked if x["date"]==latest),key=lambda x:(-x["equal_weight_rank_score"],x["sector_label"])),
        "excluded_aggregate_labels":sorted(EXCLUDED),"minimum_peers":MIN_PEERS,"equal_weight_not_optimized":True,
        "peer_overlap_not_certified":True,"historical_sector_membership_verified":False,
        "historical_availability_verified":False,"tpex_sector_history_verified":False,"price_index_not_total_return":True,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED","rows":rows}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","pilot","history","relative","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.pilot,x.history,x.relative,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"]),"latest_ranks":r["latest_ranks"][:10]},ensure_ascii=False,indent=2,allow_nan=False));print(x.output)
if __name__=="__main__":main()
