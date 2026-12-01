"""In-memory stock drilldown from authenticated daily records."""
from html import escape
import math
from scripts.v51_research_settlement import selections
from scripts.v51_dashboard_fundamentals import render_fundamentals
from scripts.v51_dashboard_valuation import render_valuation

LABELS=("5日價格變動比例","20日價格變動比例","MA20乖離比例","MA55乖離比例",
        "RSI14／100","ATR14／收盤價","儲存成交量／MA20",
        "SMC 趨勢方向","SMC 多方 BOS","SMC 空方 BOS",
        "SMC 多方 CHoCH","SMC 空方 CHoCH",
        "外資20日淨額／儲存成交量","投信20日淨額／儲存成交量","自營商20日淨額／儲存成交量")

def stock_details(records,features,scores,signal):
    cohort,_=selections(scores)
    keys=set(cohort)
    rmap={}
    for r in records:
        k=r["market"],r["stock_id"]
        if k in rmap:
            raise ValueError("DETAIL_DUPLICATE_RECORD")
        rmap[k]=r
    by={}
    for m,s,x in features:
        k=m,s
        if (k not in keys or s in by or k not in rmap or len(x)!=15
            or any(type(v) not in (float,int) or not math.isfinite(v) for v in x)):
            raise ValueError("DETAIL_FEATURE")
        r=rmap[k]
        bars=r["adjusted"][-60:]
        raw=r["raw20"][-1]
        if (x[:12]!=r["technical"] or len(bars)!=60 or bars[-1][0]!=signal or raw[0]!=signal):
            raise ValueError("DETAIL_RECORD_BINDING")
        by[s]={"market":m,"features":list(x),"bars":bars,"raw_close":raw[2]/10000,
               "raw_open":raw[1]/10000,"scores":{}}
    if set(by)!={s for m,s in cohort}:
        raise ValueError("DETAIL_COHORT")
    for name,rows in scores.items():
        for row in rows:
            by[row["stock_id"]]["scores"][name]={"rank":row["rank"],"research_score":row["research_score"],
                                                "top20pct":row["top20pct"]}
    return by

def candles(bars):
    if len(bars)!=60:
        raise ValueError("DETAIL_CHART_LENGTH")
    hi=max(r[2] for r in bars)
    lo=min(r[3] for r in bars)
    if not 0<lo<=hi or not math.isfinite(hi):
        raise ValueError("DETAIL_CHART_PRICE")
    span=hi-lo
    def y(v):
        return 24+200*((hi-v)/span if span else .5)
    out=['<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="最近60交易日研究調整價格K線" viewBox="0 0 720 255" style="width:100%;height:auto;background:#142239;border-radius:10px">']
    for p in (0,.25,.5,.75,1):
        v=hi-span*p
        yy=24+200*p
        out.append(f'<path d="M10 {yy:.2f} H630" stroke="#31435a"/><text x="637" y="{yy+4:.2f}" font-size="11" fill="#9cacc0">{v:.5g}</text>')
    for i,(d,o,h,l,c,v) in enumerate(bars):
        xx=15+i*10.2
        color="#f16d79" if c>o else "#42b899" if c<o else "#9cacc0"
        yy=min(y(o),y(c))
        height=max(1,abs(y(c)-y(o)))
        out.append(f'<g><title>{escape(d)} O {o:.6g} H {h:.6g} L {l:.6g} C {c:.6g}</title><path d="M{xx:.2f} {y(h):.2f} V{y(l):.2f}" stroke="{color}"/><rect x="{xx-3:.2f}" y="{yy:.2f}" width="6" height="{height:.2f}" fill="{color}"/></g>')
    out.append(f'<text x="12" y="246" font-size="11" fill="#9cacc0">{escape(bars[0][0])}</text><text x="630" y="246" text-anchor="end" font-size="11" fill="#9cacc0">{escape(bars[-1][0])}</text></svg>')
    return "".join(out)

def render_stock(data,code,css):
    if (data.get("research_only") is not True or data.get("trade_authorized") is not False
        or data.get("model_release")!="BLOCKED" or data.get("prospective_holdout_started") is not False):
        raise ValueError("DETAIL_RELEASE_GUARD")
    r=data["stock_details"][code]
    market="上市" if r["market"]=="twse" else "上櫃"
    parts=['<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>個股研究</title><style>',css,
           '</style></head><body><main><a href="?">返回研究中心</a><h1>'+escape(code)+(' '+escape(r["quote_name"]) if r.get("quote_name") else '')+' · '+market+'</h1>',
           '<p>訊號日期：'+escape(data["signal_date"])+' · 法人參考：'+escape(data["chip_reference_date"])+'</p>',
           '<div class="notice">研究用途 · BLOCKED。模型分數不是機率、預期報酬或交易指令。'+
           ('今日法人續接未完成。' if data.get("partial_bundle") else '')+'</div>',
           '<div class="grid"><div class="tile">原始收盤價（元）<span class="value">'+format(r["raw_close"],".6g")+'</span></div>',
           '<div class="tile">原始開盤價（元）<span class="value">'+format(r["raw_open"],".6g")+'</span></div>',
           *(['<div class="tile">原始最高價（元）<span class="value">'+format(r["raw_high"],".8g")+'</span></div>',
              '<div class="tile">原始最低價（元）<span class="value">'+format(r["raw_low"],".8g")+'</span></div>',
              '<div class="tile">當日成交股數<span class="value">'+format(r["quote_volume"],",d")+'</span></div>'] if "raw_high" in r else []),
           '</div>',
           ('<p class="muted">名稱及當日行情來自已封存的官方日報；非上市資格認證。上櫃成交股數採全交易範圍來源。</p>' if "raw_high" in r else ''),
           '<h2>最近60交易日 K 線</h2><p class="muted">研究用連續調整價格，非原始歷史成交價。紅漲綠跌指單日收盤相對開盤。公司行動完整性未獨立認證。</p>',
           candles(r["bars"]),'<h2>雙模型研究評分</h2><div class="grid">']
    for name,x in r["scores"].items():
        parts.append('<div class="tile">'+escape(name)+'<span class="value">'+format(x["research_score"],".8g")+
                     '</span>原始排名 '+str(x["rank"])+'／'+str(data["counts"]["joined_rows"])+
                     (' · 前20%' if x["top20pct"] else '')+'</div>')
    parts.append('</div><h2>15項模型輸入特徵</h2><p>封存原值，尚未經截面排名轉換；列表末三項法人因子為上一交易日參考窗口。</p><table><thead><tr><th>因子</th><th>數值</th></tr></thead><tbody>')
    for label,x in zip(LABELS,r["features"]):
        parts.append('<tr><td>'+label+'</td><td>'+format(x,".8g")+'</td></tr>')
    parts.append('</tbody></table>')
    parts.append(render_fundamentals(r.get("fundamentals")))
    parts.append(render_valuation(r.get("valuation"),data["signal_date"]))
    parts.append('<h2>其他資訊</h2><p>尚無通過驗證的上漲機率與實際績效；不顯示虛構值。</p></main></body></html>')
    return "".join(parts).encode("utf-8")
