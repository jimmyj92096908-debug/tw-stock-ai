"""Offline, point-in-time benchmark adapter and matched-cohort RS ranking.

Inputs are supplied by the caller, not independently authenticated here.
No network, database writes, or orders. Price-return comparisons only.
"""
from decimal import Decimal as D, localcontext
from collections import defaultdict
from scripts import v100_main_trend_factors as trend
from scripts import v95_wave_structure_research as wave

MARKET_INDEX={"twse":"TAIEX","tpex":"OTC"}
HORIZONS=(20,60,120)
EXCLUDED={"1589","1808"}

def identity(m,s):
    if m not in MARKET_INDEX or not isinstance(s,str) or len(s)!=4 or not s.isascii() or not s.isdigit() or s in EXCLUDED:
        raise ValueError("STOCK_IDENTITY")
    return m,s

def memberships(records,as_of):
    """Latest dated, already observed membership event per security.

    Retrospective current classifications must not be backdated. Every event
    requires a publication/observation day and effective day. Unknown remains
    unknown. An explicit null sector removes the previous membership.
    """
    out={}
    seen={}
    for r in records:
        key=identity(r["market"],r["stock_id"])
        effective=trend.day(r["effective_date"])
        observed=trend.day(r["observed_date"])
        sector=r["sector"]
        if sector is not None and (not isinstance(sector,str) or not sector.strip() or sector!=sector.strip()):
            raise ValueError("SECTOR")
        if effective>as_of or observed>as_of:
            continue
        stamp=(effective,observed)
        event=(key,stamp)
        if event in seen and sector!=seen[event]:
            raise ValueError("MEMBERSHIP_CONFLICT")
        seen[event]=sector
        if key not in out or stamp>out[key][0]:
            out[key]=(stamp,sector)
    return {k:{"sector":v[1],"effective_date":v[0][0],"observed_date":v[0][1]} for k,v in out.items()}

def index_rows(records,calendar,as_of):
    """Require date, source identifier, basis, and observed date per row.

    Late-captured history is excluded rather than asserted available.
    Observation dates are caller claims, not independent evidence.
    """
    out=defaultdict(dict)
    cal=set(calendar)
    for r in records:
        m=r["market"]
        kind=r["kind"]
        code=r["code"]
        if m not in MARKET_INDEX or kind not in ("market","sector") or not isinstance(code,str) or not code.strip():
            raise ValueError("BENCHMARK_IDENTITY")
        if kind=="market" and code!=MARKET_INDEX[m]:
            raise ValueError("BENCHMARK_MARKET")
        d=trend.day(r["date"])
        observed=trend.day(r["observed_date"])
        if d not in cal or observed<d:
            raise ValueError("BENCHMARK_DATE")
        if r["basis"]!="price_return" or not isinstance(r["source"],str) or not r["source"].strip():
            raise ValueError("BENCHMARK_BASIS_OR_SOURCE")
        if d>as_of or observed>as_of:
            continue
        close=wave.number(r["close"])
        key=(m,kind,code)
        if d in out[key]:
            raise ValueError("BENCHMARK_DUPLICATE")
        out[key][d]={"date":d,"close":str(close),"observed_date":observed,"source":r["source"]}
    for series in out.values():
        if len({r["source"] for r in series.values()})!=1:
            raise ValueError("BENCHMARK_SOURCE_MIX")
    return {k:[v[d] for d in sorted(v)] for k,v in out.items()}

def midranks(values):
    """Percentile midrank [0,1], ties share rank; singleton undefined."""
    n=len(values)
    if n<2:
        return {k:None for k in values}
    items=sorted(values.items(),key=lambda kv:kv[1])
    out={}
    i=0
    while i<n:
        j=i+1
        while j<n and items[j][1]==items[i][1]:
            j+=1
        rank=D(i+j-1)/(2*(n-1))
        for k,_ in items[i:j]:
            out[k]=str(rank)
        i=j
    return out

def analyze(calendar,stocks,benchmarks,membership,*,as_of,expected_roster,min_cohort=10):
    """Compute RS and within-market/sector ranks on explicit eligible roster.

    Missing stock/reference histories stay missing. Ranks are conditional on
    observed complete RS values, not full-market rankings. No cross-market
    comparison of RS values against different indices.
    """
    cal=list(map(trend.day,calendar))
    if cal!=sorted(set(cal)) or trend.day(as_of) not in cal:
        raise ValueError("CALENDAR")
    if type(min_cohort) is not int or min_cohort<2:
        raise ValueError("MIN_COHORT")
    roster=[identity(*k) for k in expected_roster]
    if len(roster)!=len(set(roster)) or not roster:
        raise ValueError("ROSTER")
    expected=set(roster)
    mem=memberships(membership,as_of)
    refs=index_rows(benchmarks,cal,as_of)
    data={}
    for r in stocks:
        key=identity(r["market"],r["stock_id"])
        if key not in expected or key in data:
            raise ValueError("STOCK_SCOPE")
        if r["price_basis"]!="raw":
            raise ValueError("STOCK_BASIS")
        data[key]=r["rows"]
    rows={}
    cohorts=defaultdict(list)
    with localcontext() as ctx:
        ctx.prec=34
        for m,s in sorted(expected):
            key=(m,s)
            info=mem.get(key)
            sector=info["sector"] if info else None
            market_ref=refs.get((m,"market",MARKET_INDEX[m]),[])
            sector_ref=refs.get((m,"sector",sector),[]) if sector else []
            f={f"rs_{kind}{n}":None for kind in ("market","sector") for n in HORIZONS}
            if data.get(key):
                _,_,bars,_=trend.aligned(cal,data[key],as_of)
                for kind,ref in (("market",market_ref),("sector",sector_ref)):
                    x=trend.leadership(bars,trend.reference(ref,set(cal),as_of))
                    f.update({f"rs_{kind}{n}":None if x[str(n)] is None else str(x[str(n)]) for n in HORIZONS})
            rows[key]={"market":m,"stock_id":s,"membership":info,"fields":f,"ranks":{},
                       "stock_history_supplied":bool(data.get(key))}
            cohorts[(m,"market",MARKET_INDEX[m])].append(key)
            if sector is not None:
                cohorts[(m,"sector",sector)].append(key)
        audits=[]
        for (m,kind,code),keys in sorted(cohorts.items()):
            for n in HORIZONS:
                field=f"rs_{kind}{n}"
                valid={k:D(rows[k]["fields"][field]) for k in keys if rows[k]["fields"][field] is not None}
                ranks=midranks(valid) if len(valid)>=min_cohort else {}
                for k in keys:
                    rows[k]["ranks"][field]=ranks.get(k)
                audits.append({"market":m,"kind":kind,"code":code,"horizon":n,"expected":len(keys),
                               "numeric":len(valid),"missing":len(keys)-len(valid),
                               "ranked":len(ranks),"complete_observed_cohort":len(valid)==len(keys)})
        for row in rows.values():
            for field in row["fields"]:
                row["ranks"].setdefault(field,None)
        return {"as_of":as_of,"expected_roster":len(expected),"stock_histories":sum(x["stock_history_supplied"] for x in rows.values()),
                "rows":list(rows.values()),"cohorts":audits,"missing_sector_membership":sum(not x["membership"] or x["membership"]["sector"] is None for x in rows.values()),
                "benchmark_series":len(refs),"ranks_conditional_on_observed_cohort":True,
                "source_authenticity_verified":False,"historical_availability_verified":False,
                "historical_roster_verified":False,"sector_membership_verified":False,
                "corporate_actions_verified":False,"price_return_only":True,
                "sector_reference_uses_as_of_membership_not_continuous_membership":True,
                "observation_day_not_intraday_cutoff_certification":True,
                "research_only":True,"approved_training_rows":0,"model_release":"BLOCKED",
                "trade_authorized":False}
