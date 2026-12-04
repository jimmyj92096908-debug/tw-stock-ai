"""V110O: reuse frozen OTC price benchmark; no TRI benchmark or model admission."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
from scripts import v110_tpex_sector_momentum as n
from scripts import v110_sector_index_source_pilot as a

p=n.p
require=n.require
MOMENTUM_SHA="cb44c96d42849953bf215c4d8d32287aea58ca6a6055b953b678739a59c399ab"
d=a.e.d

def no_network(*args,**kwargs):
    raise AssertionError("NETWORK_FORBIDDEN")

def benchmark(root,cal,dual):
    require([r["date"] for r in dual["rows"]]==cal and dual["price_index_not_total_return"] is True
        and dual["historical_availability_verified"] is False,"BENCHMARK_SCOPE")
    store=root/d.STORE
    require(store.is_dir() and not p._is_reparse(store)
        and not (root/(d.STORE+".lock")).exists(),"CACHE_SCOPE")
    scan=d.batch(store,cal,0,fetcher=no_network,pause=no_network)
    require(scan["status"]=="V109D_HISTORY_COMPLETE" and scan["saved_months"]==scan["matched_months"]==61
        and scan["matched_reference_sessions"]==1216 and scan["http_request_attempts"]==0
        and scan["new_saved_months"]==0 and scan["cache_bytes"]==104314
        and scan["stop_reason"] is None and sorted(scan["closes"])==cal,"BENCHMARK_REPLAY")
    require(all(z["fields"]==a.e.SCHEMA and z["close_field"]=="收市"
        for z in scan["profiles"].values()),"BENCHMARK_SCHEMA")
    idx={day:Decimal(value) for day,value in scan["closes"].items()}
    require(all(idx[r["date"]]==Decimal(r["otc_metrics"]["close"]) for r in dual["rows"]),
        "OTC_CLOSE_PARITY")
    return idx

def overlay(factors,cal,idx):
    require(cal==sorted(set(cal)) and set(cal)==set(idx)
        and all(isinstance(v,Decimal) and v.is_finite() and v>0 for v in idx.values()),"BENCHMARK_CALENDAR")
    pos={day:i for i,day in enumerate(cal)}
    prices={}
    counts=Counter();directions={str(w):Counter() for w in n.WINDOWS}
    rows=[]
    for r in factors:
        day,s=r["date"],r["sector_label"]
        require(day in pos and r["market"]=="tpex" and r["model_admitted"] is False
            and r["historical_available_at"] is None and r["market_benchmark_verified"] is False,
            "FACTOR_SCOPE")
        key=(day,s);price=Decimal(r["price_close"])
        require(key not in prices and price.is_finite() and price>0,"PRICE_KEY")
        prices[key]=Fraction(price)
    require({day for day,s in prices}==set(cal),"FACTOR_CALENDAR")
    for r in factors:
        day,s=r["date"],r["sector_label"];i=pos[day]
        windows={}
        for w in n.WINDOWS:
            k=str(w);old=r["windows"][k]
            if old is None:
                windows[k]=None
                continue
            require(i>=w and old["start_date"]==cal[i-w]
                and all((cal[j],s) in prices for j in range(i-w,i+1)),"WINDOW_CONTIGUITY")
            require(old["market_relative_return_percent"] is None,"PRIOR_RELATIVE")
            g=prices[day,s]/prices[cal[i-w],s]
            b=Fraction(idx[day])/Fraction(idx[cal[i-w]])
            require(n.display(100*(g-1))==old["price"]["return_percent"],"PRICE_RETURN_PARITY")
            relative=g/b-1
            direction="OUTPERFORM" if relative>0 else "UNDERPERFORM" if relative<0 else "TIE"
            windows[k]={"start_date":cal[i-w],"sector_price_return_percent":n.display(100*(g-1)),
                "otc_price_return_percent":n.display(100*(b-1)),
                "price_relative_return_percent":n.display(100*relative),"relative_direction":direction,
                "total_return_relative_percent":None}
            counts[k]+=1;directions[k][direction]+=1
        rows.append({"date":day,"market":"tpex","sector_label":s,"source_sha256":r["source_sha256"],
            "otc_close":format(idx[day],"f"),"windows":windows,
            "historical_available_at":None,"model_admitted":False})
    return {"rows":rows,"relative_window_counts":dict(counts),
        "direction_counts":{k:dict(v) for k,v in directions.items()},
        "relative_rows_any_window":sum(any(v is not None for v in r["windows"].values()) for r in rows)}

def run(root,values,momentum,dual_path):
    root,values,momentum,dual_path=map(lambda q:Path(q).absolute(),(root,values,momentum,dual_path))
    require(root==values.parent==momentum.parent==dual_path.parent and root.is_dir()
        and not any(p._is_reparse(q) for q in (root,momentum,dual_path)),"PRIVATE_SCOPE")
    raw=p.read_bounded(momentum,96*1024*1024)
    require(p.sha(raw)==MOMENTUM_SHA,"V110N_SHA")
    prior=a.decode(raw)
    replay=n.run(root,values)
    require(json.loads(json.dumps(replay,ensure_ascii=False))==prior,"V110N_REPLAY_PARITY")
    cal=sorted({r["date"] for r in prior["rows"]})
    require(len(cal)==1216,"REFERENCE_SESSIONS")
    dual=a.gate(dual_path)
    idx=benchmark(root,cal,dual)
    result=overlay(prior["rows"],cal,idx)
    require(len(result["rows"])==25619 and result["relative_window_counts"]==prior["window_eligible_rows"]
        and result["relative_rows_any_window"]==25139,"RELATIVE_COUNTS")
    return {"status":"V110O_TPEX_PRICE_RELATIVE_RESEARCH_COMPLETE","momentum_sha256":MOMENTUM_SHA,
        "value_archive_sha256":n.VALUE_SHA,"dual_market_sha256":a.PARENT_SHA,
        "benchmark_source":d.URL,"benchmark_receipts_replayed":61,"reference_sessions":len(cal),
        "factor_rows":len(result["rows"]),"price_relative_window_values":sum(result["relative_window_counts"].values()),
        "benchmark_price_close_replay_verified":True,"independent_index_crosscheck":False,
        "benchmark_total_return_verified":False,"total_return_relative_window_values":0,
        "relative_basis":"sector price growth factor / OTC price growth factor - 1",
        "outside_window_rows_used":0,**result,**{k:0 for k in n.ZERO_FIELDS},
        **{k:False for k in n.FALSE_FIELDS},"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","values","momentum","dual","output"):
        ap.add_argument("--"+key,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.values,x.momentum,x.dual)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)

if __name__=="__main__":main()
