"""V110N: exact, causal TPEx sector momentum and peer ranks; no benchmark or model admission."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
import json
from pathlib import Path
from scripts import v110_tpex_sector_value_archive as m

p=m.p
require=m.require
VALUE_SHA="36477c2e8fab486c25d056d4b3fabb5f9b61fe4b5cb40603018539974616bfe2"
WINDOWS=(20,60,120)
KINDS=("price","total_return")
EXCLUDED={"電子工業類"}
ZERO_FIELDS=("sector_price_rows_admitted","sector_total_return_rows_admitted",
    "approved_training_rows","approved_total_return_rows","model_fit_runs","http_requests",
    "production_neon_writes","line_messages_sent")
FALSE_FIELDS=("source_origin_authenticated","historical_availability_verified",
    "historical_sector_membership_verified","trade_authorized")

def display(v):
    with localcontext() as ctx:
        ctx.prec=40
        return format((Decimal(v.numerator)/Decimal(v.denominator)).quantize(Decimal("0.00000001")),"f")

def gate(path):
    require(path.is_file() and not p._is_reparse(path),"ARCHIVE_SCOPE")
    raw=p.read_bounded(path,64*1024*1024)
    require(p.sha(raw)==VALUE_SHA,"V110M_SHA")
    z=m.l.j.i.decode(raw)
    require(z["status"]=="V110M_TPEX_VALUE_ARCHIVE_RESEARCH_COMPLETE"
        and z["parent_sha256"]==m.PARENT_SHA and z["reference_months"]==61
        and z["reference_sessions"]==1216 and z["price_rows"]==z["total_return_rows"]==25619
        and z["in_window_rows"]==len(z["rows"])==51238
        and z["excluded_outside_window_rows"]==len(z["outside_window_rows"])==684
        and len(z["source_jobs"])==61 and z["model_release"]=="BLOCKED","V110M_GATE")
    require(all(type(z[k]) is int and z[k]==0 for k in ZERO_FIELDS)
        and all(z[k] is False for k in FALSE_FIELDS),"V110M_SAFETY")
    return z

def paired(rows,cal):
    require(bool(cal) and list(cal)==sorted(set(cal)),"CALENDAR")
    pos={d:i for i,d in enumerate(cal)}
    pairs={};bases={}
    for r in rows:
        d,s,k=r["date"],r["sector_label"],r["kind"]
        require(d in pos and k in KINDS and r["market"]=="tpex"
            and r["historical_available_at"] is None and r["model_admitted"] is False,"ROW_SCOPE")
        require(r["index_label"]==s+("指數" if k=="price" else "報酬指數"),"LABEL_PAIR")
        require(bases.setdefault((s,k),r["base_date"])==r["base_date"] and r["base_date"]<=d,"BASE_DRIFT")
        v=Decimal(r["close"])
        require(v.is_finite() and v>0,"VALUE_RANGE")
        pair=pairs.setdefault((d,s),{})
        require(k not in pair,"DUPLICATE_ROW")
        pair[k]=(Fraction(v),r)
    require({d for d,s in pairs}==set(cal),"CALENDAR_COVERAGE")
    require(all(set(z)==set(KINDS) and z["price"][1]["source_sha256"]==z["total_return"][1]["source_sha256"]
        for z in pairs.values()),"PAIR_PARITY")
    return pairs,pos

def percentile(scores):
    n=len(scores)
    require(n>=2,"PEER_COUNT")
    counts=Counter(scores.values());ranks={};lower=0
    for val,count in sorted(counts.items()):
        ranks[val]=Fraction(100*(2*lower+count-1),2*(n-1))
        lower+=count
    return {k:ranks[v] for k,v in scores.items()}

def features(rows,cal):
    pairs,pos=paired(rows,cal)
    history=defaultdict(list);by_day=defaultdict(dict);out=[]
    valid=Counter();ranked=Counter();cohorts=Counter();changes=0
    for (d,s),pair in sorted(pairs.items()):
        h=history[s];i=pos[d]
        if h and h[-1][0]!=i-1:h.clear()
        h.append((i,pair))
        if len(h)>max(WINDOWS)+1:h.pop(0)
        z={"market":"tpex","date":d,"sector_label":s,
            "price_close":pair["price"][1]["close"],"total_return_close":pair["total_return"][1]["close"],
            "price_base_date":pair["price"][1]["base_date"],"total_return_base_date":pair["total_return"][1]["base_date"],
            "source_sha256":pair["price"][1]["source_sha256"],"windows":{},
            "rank_excluded_aggregate":s in EXCLUDED,"peer_count":None,"peer_percentiles":None,
            "price_rank_score":None,"total_return_rank_score":None,
            "price_rank_change_5_sessions":None,"total_return_rank_change_5_sessions":None,
            "market_benchmark_verified":False,"historical_available_at":None,"model_admitted":False}
        scores={}
        for w in WINDOWS:
            if len(h)<=w:
                z["windows"][str(w)]=None
                continue
            valid[w]+=1
            entry={"start_date":cal[i-w],"market_relative_return_percent":None}
            for k in KINDS:
                now=pair[k][0];before=h[-w-1][1][k][0]
                ret=100*(now/before-1)
                ma=sum((q[k][0] for _,q in h[-w:]),Fraction(0))/w
                entry[k]={"return_percent":display(ret),"above_ma":now>ma,"positive_return":ret>0}
                scores[(k,w)]=ret
            z["windows"][str(w)]=entry
        out.append(z)
        if len(scores)==len(WINDOWS)*len(KINDS) and s not in EXCLUDED:
            by_day[d][s]=(z,scores)
    prior={}
    for d in cal:
        pool=by_day[d]
        if len(pool)<2:continue
        roster=tuple(sorted(pool))
        cohorts[len(roster)]+=1
        pct={(k,w):percentile({s:pool[s][1][k,w] for s in roster}) for k in KINDS for w in WINDOWS}
        scores={}
        for s in roster:
            z=pool[s][0]
            z["peer_count"]=len(roster)
            z["peer_percentiles"]={k:{str(w):display(pct[k,w][s]) for w in WINDOWS} for k in KINDS}
            scores[s]={k:sum((pct[k,w][s] for w in WINDOWS),Fraction(0))/len(WINDOWS) for k in KINDS}
            for k in KINDS:z[k+"_rank_score"]=display(scores[s][k])
            ranked["rows"]+=1
            old=prior.get(pos[d]-5)
            if old is not None and old[0]==roster:
                for k in KINDS:z[k+"_rank_change_5_sessions"]=display(scores[s][k]-old[1][s][k])
                changes+=1
        prior[pos[d]]=(roster,scores)
    return {"rows":out,"window_eligible_rows":{str(w):valid[w] for w in WINDOWS},
        "ranked_rows":ranked["rows"],"ranked_dates":sum(cohorts.values()),
        "rank_change_rows":changes,"peer_count_dates":dict(sorted(cohorts.items()))}

def run(root,values):
    root,values=map(lambda q:Path(q).absolute(),(root,values))
    require(values.parent==root,"PRIVATE_SCOPE")
    z=gate(values)
    cal=sorted({r["date"] for r in z["rows"]})
    require(len(cal)==1216 and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","REFERENCE_WINDOW")
    r=features(z["rows"],cal)
    require(len(r["rows"])==25619 and r["window_eligible_rows"]=={"20":25139,"60":24211,"120":22831}
        and r["ranked_rows"]==21735 and r["ranked_dates"]==1096
        and r["rank_change_rows"]==21455 and r["peer_count_dates"]=={17:120,18:267,21:709},"MOMENTUM_COUNTS")
    return {"status":"V110N_TPEX_PEER_MOMENTUM_RESEARCH_COMPLETE","value_archive_sha256":VALUE_SHA,
        "reference_sessions":len(cal),"factor_rows":len(r["rows"]),"excluded_aggregate_labels":sorted(EXCLUDED),
        "rank_policy":"same-day complete 20/60/120 peers, midrank ties, equal window weights, separate price/TRI",
        "rank_change_policy":"five reference sessions, identical eligible cohort",
        "outside_window_rows_used":0,"market_benchmark_verified":False,
        "market_relative_rows":0,**r,**{k:0 for k in ZERO_FIELDS},**{k:False for k in FALSE_FIELDS},
        "model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","values","output"):ap.add_argument("--"+n,type=Path,required=True)
    a=ap.parse_args()
    require(a.output.absolute().parent==a.root.absolute() and a.output.suffix==".json"
        and not a.output.exists() and not a.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(a.root,a.values)
    p.write_json(a.output,r)
    print(json.dumps({**r,"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":main()
