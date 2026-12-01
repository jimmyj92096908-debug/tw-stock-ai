"""Fixed-current-weight historical scenario from authenticated 60-session research bars."""
from datetime import date
from html import escape
import math
import numpy as np

def blocked(reason):
    return {"status":reason,"returns":0,"actual_portfolio_performance":False}

def history(result,details,signal):
    if not result["complete"]:
        return blocked("MISSING_CURRENT_PRICE")
    rows=result["rows"]
    if not 1<=len(rows)<=100:
        return blocked("INVALID_HOLDINGS")
    dates=None
    series=[]
    weights=[]
    codes=[]
    for r in rows:
        code=r["code"]
        bars=details.get(code,{}).get("bars")
        if not isinstance(bars,list) or len(bars)!=60:
            return blocked("MISSING_60_SESSION_HISTORY")
        try:
            if any(len(b)!=6 for b in bars):
                return blocked("INVALID_HISTORY")
            ds=[b[0] for b in bars]
            if (ds!=sorted(set(ds)) or ds[-1]!=signal or any(
                date.fromisoformat(d).isoformat()!=d or date.fromisoformat(d).weekday()>=5 for d in ds)):
                return blocked("INVALID_HISTORY_DATES")
            if dates is not None and ds!=dates:
                return blocked("UNALIGNED_HISTORY")
            dates=ds
            if any(type(b[4]) not in (float,int) or not math.isfinite(b[4]) or b[4]<=0 for b in bars):
                return blocked("INVALID_HISTORY_PRICE")
            prices=np.asarray([b[4] for b in bars],dtype=float)
            with np.errstate(over="ignore",divide="ignore",invalid="ignore"):
                x=prices[1:]/prices[:-1]-1
            w=float(r["weight"])
            if not np.isfinite(x).all() or np.any(x<=-1) or not math.isfinite(w) or not 0<w<=1:
                return blocked("INVALID_HISTORY_VALUES")
        except (ValueError,TypeError,KeyError,OverflowError):
            return blocked("INVALID_HISTORY")
        series.append(x)
        weights.append(w)
        codes.append(code)
    if len(set(codes))!=len(codes) or not math.isclose(sum(weights),1,rel_tol=0,abs_tol=1e-10):
        return blocked("INVALID_WEIGHTS")
    x=np.column_stack(series)
    w=np.asarray(weights)
    with np.errstate(over="ignore",invalid="ignore",divide="ignore"):
        p=x@w
        wealth=np.r_[1.,np.cumprod(1+p)]
        sd=np.std(x,axis=0,ddof=1)
        portfolio_sd=float(np.std(p,ddof=1))
        drawdown=wealth/np.maximum.accumulate(wealth)-1
    if not np.isfinite(wealth).all() or np.any(wealth<=0) or not np.isfinite(sd).all() or not math.isfinite(portfolio_sd):
        return blocked("NONFINITE_SCENARIO")
    pairs=[]
    for i in range(len(codes)):
        for j in range(i+1,len(codes)):
            if min(sd[i],sd[j])>1e-12:
                corr=float(np.dot((x[:,i]-x[:,i].mean())/sd[i],(x[:,j]-x[:,j].mean())/sd[j])/58)
                if not math.isfinite(corr) or abs(corr)>1+1e-10:
                    return blocked("INVALID_CORRELATION")
                pairs.append({"a":codes[i],"b":codes[j],"correlation":min(1.,max(-1.,corr))})
    pairs.sort(key=lambda r:(-r["correlation"],r["a"],r["b"]))
    # Third worst of 59 returns: empirical lower-tail order statistic, not a calibrated VaR.
    tail=float(np.sort(p)[2])
    avg=float(np.dot(w,sd))
    return {"status":"HISTORICAL_FIXED_WEIGHT_SCENARIO","first_date":dates[0],"last_date":dates[-1],
            "returns":len(p),"holdings":len(codes),"compound":float(wealth[-1]-1),
            "daily_sample_volatility":portfolio_sd,"max_drawdown":float(drawdown.min()),
            "worst_day":float(p.min()),"third_worst_day":tail,
            "third_worst_day_value_change":float(result["total_value"])*tail,
            "weighted_individual_daily_volatility":avg,
            "highest_correlation_pairs":pairs[:5],"correlation_pairs_available":len(pairs),
            "actual_portfolio_performance":False,"fixed_current_weights_daily_rebalanced":True,
            "research_adjusted_prices_not_verified_total_return":True}

def render_history(r):
    out=['<h2>近60交易日持股歷史風險情境</h2><p>以目前市值權重回套歷史，每日假設再平衡、無交易成本；不是當時真實持股或投資績效。採研究調整價格，非已認證總報酬。</p>']
    if r["status"]!="HISTORICAL_FIXED_WEIGHT_SCENARIO":
        return "".join(out)+('<div class="notice">缺少完整且對齊的60日價格或權重，停止整體風險計算：'+escape(r["status"])+'</div>')
    out.append('<p>'+escape(r["first_date"])+' 至 '+escape(r["last_date"])+' · 59筆共同日報酬。</p><div class="grid">')
    for label,key in (("日波動率","daily_sample_volatility"),("情境複利","compound"),
                      ("情境最大回撤","max_drawdown"),("最差單日","worst_day"),("第三差單日","third_worst_day"),
                      ("加權個股日波動","weighted_individual_daily_volatility")):
        out.append('<div class="tile">'+label+'<span class="value">'+format(r[key]*100,".2f")+'%</span></div>')
    out.append('<div class="tile">第三差單日市值變化（元）<span class="value">'+format(r["third_worst_day_value_change"],",.2f")+'</span></div></div>')
    out.append('<p>第三差單日是59筆歷史報酬中的第三小值，並非已校準的95% VaR、未來損失上限或機率。樣本短，未年化。</p><h3>相關性最高的持股組合（最多5組）</h3>')
    if not r["highest_correlation_pairs"]:
        out.append('<p>單一持股或價格報酬近乎固定，無可用配對相關性。</p>')
    else:
        out.append('<table><thead><tr><th>股票</th><th>Pearson 相關係數</th></tr></thead><tbody>')
        for pair in r["highest_correlation_pairs"]:
            out.append('<tr><td>'+escape(pair["a"])+'／'+escape(pair["b"])+'</td><td>'+format(pair["correlation"],".4f")+'</td></tr>')
        out.append('</tbody></table>')
    out.append('<p class="muted">相關性為同一短期研究窗口的觀察值，不保證未來分散效果。無缺漏填補、無現金或股利入帳。</p>')
    return "".join(out)
