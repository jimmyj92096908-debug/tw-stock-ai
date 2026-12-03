"""Prefix-only main-uptrend research factors, with strict calendar alignment.
No fitted regime, publication certification, or trading authorization.
"""
from datetime import date
from decimal import Decimal as D, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v97_trend_entry_research as trend
from scripts import v96_volume_breakout_research as vol

def day(s):
    if not isinstance(s,str) or date.fromisoformat(s).isoformat()!=s:
        raise ValueError("DATE")
    return s

def week(s):
    d=date.fromisoformat(s).isocalendar()
    return (d.year,d.week)

def aligned(calendar,rows,as_of):
    cal=list(map(day,calendar))
    if cal!=sorted(set(cal)) or day(as_of) not in cal:
        raise ValueError("CALENDAR")
    rows=list(rows)
    bars=wave.validate(rows)
    i=cal.index(as_of)
    if not bars or bars[-1].day!=as_of:
        raise ValueError("AS_OF")
    if [b.day for b in bars]!=cal[i-len(bars)+1:i+1] or len(bars)>i+1:
        raise ValueError("MISSING_OR_EXTRA_SESSION")
    return cal,rows,bars,i

def weekly(cal,bars,i):
    # A supplied scheduled next session in another ISO week establishes
    # the last session of a week. Unknown terminal boundary stays unknown.
    # Skip the first week unless its start is known from an earlier session.
    start=i-len(bars)+1
    grouped=[]
    for j,b in enumerate(bars,start):
        if j+1>=len(cal) or week(cal[j+1])==week(b.day):
            continue
        k=j
        while k>0 and week(cal[k-1])==week(b.day):
            k-=1
        if k<start or k==0:
            continue
        grouped.append(b)
    return grouped

def dmi(bars,n=14):
    # Wilder initialization: first n true ranges and directional movements;
    # first ADX is the mean of the first n DX values.
    tr=[]; pos=[]; neg=[]
    for a,b in zip(bars,bars[1:]):
        u=b.high-a.high
        d=a.low-b.low
        tr.append(max(b.high-b.low,abs(b.high-a.close),abs(b.low-a.close)))
        pos.append(u if u>0 and u>d else D(0))
        neg.append(d if d>0 and d>u else D(0))
    if len(tr)<n:
        return None,None,None
    t,p,m=(sum(x[:n]) for x in (tr,pos,neg))
    dx=[]
    for j in range(n-1,len(tr)):
        if j>=n:
            t=t-t/n+tr[j]; p=p-p/n+pos[j]; m=m-m/n+neg[j]
        plus=100*p/t if t else D(0)
        minus=100*m/t if t else D(0)
        dx.append(100*abs(plus-minus)/(plus+minus) if plus+minus else D(0))
    adx=None
    if len(dx)>=n:
        adx=sum(dx[:n])/n
        for x in dx[n:]:
            adx=(adx*(n-1)+x)/n
    return plus,minus,adx

def leadership(bars,benchmark):
    """Relative cumulative price performance, not RSI or a percentile rank.
    Exact endpoint AND intervening-session match is required for each horizon.
    Caller must attest a common return basis separately; no forward fill.
    """
    result={}
    for n in (20,60,120):
        if len(bars)<=n or any(b.day not in benchmark for b in bars[-n-1:]):
            result[str(n)]=None
        else:
            a,b=bars[-n-1],bars[-1]
            result[str(n)]=(b.close/a.close)/(benchmark[b.day]/benchmark[a.day])-1
    return result

def reference(rows,cal,as_of):
    out={}
    last=None
    for r in rows:
        d=day(r["date"])
        if d>as_of or d not in cal or (last is not None and d<=last):
            raise ValueError("BENCHMARK_SCOPE")
        out[d]=wave.number(r["close"])
        last=d
    return out

def analyze(calendar,rows,*,as_of,market_reference=(),sector_reference=(),
            price_basis="raw"):
    if price_basis not in ("raw","reference_adjusted_research"):
        raise ValueError("PRICE_BASIS")
    cal,rows,bars,i=aligned(calendar,rows,as_of)
    volumes=[vol.volume(r.get("volume")) for r in rows]
    with localcontext() as ctx:
        ctx.prec=34
        f={}
        c=bars[-1].close
        for n in (20,60,120):
            ma=trend.sma(bars,n)
            prev=trend.sma(bars[:-5],n)
            f[f"ma{n}_gap"]=None if ma is None else c/ma-1
            f[f"ma{n}_slope5"]=None if prev is None else ma/prev-1
        w=weekly(cal,bars,i)
        for n in (10,30):
            ma=trend.sma(w,n)
            prev=trend.sma(w[:-1],n)
            f[f"week_ma{n}_gap"]=None if ma is None else w[-1].close/ma-1
            f[f"week_ma{n}_slope1"]=None if prev is None else ma/prev-1
        plus,minus,adx=dmi(bars)
        f.update(di_plus14=plus,di_minus14=minus,adx14=adx)
        for n in (20,60):
            v=volumes[-n:]
            total=sum(v) if len(bars)>n and len(v)==n and all(x is not None for x in v) else None
            f[f"obv_change{n}_over_volume"]=None if not total else sum(
                x*(1 if b.close>a.close else -1 if b.close<a.close else 0)
                for x,a,b in zip(v,bars[-n-1:-1],bars[-n:]))/total
        # Three nonoverlapping 10-session blocks: normalized high-low range.
        ranges=[]
        for start,end in ((-30,-20),(-20,-10),(-10,None)):
            z=bars[start:end]
            ranges.append((max(b.high for b in z)-min(b.low for b in z))/z[0].close if len(z)==10 and len(bars)>=30 else None)
        f["range_contraction_recent_prior"]=vol.ratio(ranges[2],ranges[1])
        f["range_contraction_prior_older"]=vol.ratio(ranges[1],ranges[0])
        f["volume_contraction_recent_prior"]=vol.ratio(vol.mean(volumes[-10:]),vol.mean(volumes[-20:-10])) if len(bars)>=20 else None
        vcp=None if any(x is None for x in ranges) or f["volume_contraction_recent_prior"] is None else (
            ranges[2]<ranges[1]<ranges[0] and f["volume_contraction_recent_prior"]<1)
        for name,ref in (("market",market_reference),("sector",sector_reference)):
            rs=leadership(bars,reference(ref,set(cal),as_of))
            for n,x in rs.items():
                f[f"rs_{name}{n}"]=x
        return {"as_of":as_of,"price_basis":price_basis,"fields":{k:vol.encode(x) for k,x in f.items()},
                "completed_weeks":len(w),"last_completed_week":w[-1].day if w else None,
                "vcp_like_contraction_candidate":vcp,"missing_fields":[k for k,x in f.items() if x is None],
                "calendar_independently_verified":False,"historical_availability_verified":False,
                "corporate_actions_verified":False,"benchmark_basis_verified":False,
                "sector_membership_verified":False,"cross_sectional_rank_computed":False,
                "research_only":True,"trade_authorized":False,"model_release":"BLOCKED"}
