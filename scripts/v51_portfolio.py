"""Local, stateless long-only holding valuation and concentration diagnostics."""
from decimal import Decimal,localcontext
from html import escape
import re
from urllib.parse import parse_qs

MAX_BODY=32768
MAX_ROWS=100

def parse_form(raw):
    if not 0<len(raw)<=MAX_BODY:
        raise ValueError("PORTFOLIO_BODY")
    fields=parse_qs(raw.decode("ascii"),strict_parsing=True,keep_blank_values=True,
                    max_num_fields=1,encoding="utf-8",errors="strict")
    if set(fields)!={"holdings"} or len(fields["holdings"])!=1:
        raise ValueError("PORTFOLIO_FORM")
    return parse_holdings(fields["holdings"][0])

def parse_holdings(text):
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    if not 1<=len(lines)<=MAX_ROWS:
        raise ValueError("PORTFOLIO_ROWS")
    seen=set()
    rows=[]
    for line in lines:
        m=re.fullmatch(r"([1-9][0-9]{3})[ ,\t]+([1-9][0-9]{0,8})[ ,\t]+([0-9]{1,14}(?:\.[0-9]{1,2})?)",line)
        if m is None:
            raise ValueError("PORTFOLIO_ROW")
        code,shares,cost=m.groups()
        total=Decimal(cost)
        if code in seen or code in ("1589","1808") or total<=0:
            raise ValueError("PORTFOLIO_IDENTITY_OR_COST")
        seen.add(code)
        rows.append((code,int(shares),total))
    return rows

def portfolio(rows,details):
    if not 1<=len(rows)<=MAX_ROWS or len({r[0] for r in rows})!=len(rows):
        raise ValueError("PORTFOLIO_ROWS")
    with localcontext() as ctx:
        ctx.prec=40
        valued=[]
        total_cost=Decimal(0)
        known_cost=Decimal(0)
        known_value=Decimal(0)
        for code,shares,cost in rows:
            if (not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{3}",code)
                or code in ("1589","1808") or type(shares) is not int or not 0<shares<10**9
                or not isinstance(cost,Decimal) or not cost.is_finite() or not 0<cost<10**14):
                raise ValueError("PORTFOLIO_ROW")
            total_cost+=cost
            r=details.get(code)
            if r is None:
                valued.append({"code":code,"name":None,"shares":shares,"cost":cost,
                               "close":None,"value":None,"pnl":None,"weight":None})
                continue
            close=Decimal(str(r["raw_close"]))
            if not close.is_finite() or close<=0:
                raise ValueError("PORTFOLIO_PRICE")
            value=close*shares
            known_cost+=cost
            known_value+=value
            valued.append({"code":code,"name":r.get("quote_name"),"shares":shares,"cost":cost,
                           "close":close,"value":value,"pnl":value-cost,"weight":None})
        missing=sum(r["value"] is None for r in valued)
        complete=missing==0
        if complete:
            for r in valued:
                r["weight"]=r["value"]/known_value
            largest=max(r["weight"] for r in valued)
            hhi=sum(r["weight"]**2 for r in valued)
        else:
            largest=hhi=None
        return {"rows":valued,"total_cost":total_cost,"known_cost":known_cost,
                "known_value":known_value,"known_pnl":known_value-known_cost,
                "missing":missing,"complete":complete,
                "total_value":known_value if complete else None,
                "total_pnl":known_value-total_cost if complete else None,
                "return":(known_value-total_cost)/total_cost if complete else None,
                "largest_weight":largest,"hhi":hhi,
                "uniform_down10_pnl":-known_value/10 if complete else None}

def fmt(n,percent=False):
    if n is None:
        return "—"
    return format(n*100,".2f")+"%" if percent else format(n,",.2f")

def render_portfolio(data,css,*,result=None,error=False,ledger_enabled=False,saved_version=None,ledger_error=False):
    if (data.get("research_only") is not True or data.get("trade_authorized") is not False
        or data.get("model_release")!="BLOCKED" or data.get("prospective_holdout_started") is not False):
        raise ValueError("PORTFOLIO_RELEASE_GUARD")
    out=['<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>持股分析</title><style>',css,
         '</style></head><body><main><a href="?">返回研究中心</a><h1>持股損益與集中度</h1>',
         '<div class="notice">本機試算 · BLOCKED。行情基準日：'+escape(data["signal_date"])+
         '。非即時報價。持股由您自行輸入，普通試算不保存、不連接券商、不下單。</div>',
         '<p>每行輸入「股票代號 股數 總取得成本（元，含您已計入的費用）」，最多100檔。股數非張數。同一股票先自行合併；不含現金、負債、已實現損益、未計入的股利或賣出費用。</p>',
         '<form method="post" action="?portfolio" autocomplete="off"><label for="holdings">持股資料</label><p><textarea id="holdings" name="holdings" rows="7" maxlength="10000" required style="width:100%;font:inherit" spellcheck="false"></textarea></p><button type="submit">計算持股</button>'+
         (' <button type="submit" formaction="?portfolio-save">加密儲存新版本</button>' if ledger_enabled else '')+'</form>']
    if ledger_enabled:
        out.append('<p><a href="?portfolio-saved">讀取最近加密持股</a> · 每次明確儲存建立新版本，不覆寫舊檔；請輸入完整持股清單。</p>')
        if saved_version is not None:
            out.append('<p>已讀取／儲存加密版本 '+str(saved_version)+'（0表示尚無檔案）。</p>')
        if ledger_error:
            out.append('<div class="notice">加密帳本讀取或儲存未確認成功。請檢查本機檔案，不要直接覆寫或重試。</div>')
    if error:
        out.append('<p class="notice">輸入無效：請檢查代號、正整數股數、正數總成本、重複股票或已排除股票。</p>')
    if result is not None:
        r=result
        if not r["complete"]:
            out.append('<div class="notice">有 '+str(r["missing"])+' 檔缺少已驗證行情。總市值、總損益、總報酬與整體集中度不予計算；已知部分另列。</div>')
        out.append('<div class="grid">')
        for label,n,p in (("輸入總成本",r["total_cost"],False),("總市值",r["total_value"],False),
                          ("未實現總損益",r["total_pnl"],False),("未實現報酬率",r["return"],True),
                          ("已知部分市值",r["known_value"],False),("已知部分損益",r["known_pnl"],False),
                          ("最大持股權重",r["largest_weight"],True),("HHI 集中度",r["hhi"],False),
                          ("全數下跌10%情境損失",r["uniform_down10_pnl"],False)):
            out.append('<div class="tile">'+label+'<span class="value">'+fmt(n,p)+'</span></div>')
        out.append('</div><p>HHI 為各市值權重平方和（0至1，越大越集中）。下跌10%為假設情境，不是預測、VaR 或發生機率。</p><div class="scroll"><table><thead><tr><th>代號／名稱</th><th>股數</th><th>成本</th><th>收盤</th><th>市值</th><th>未實現損益</th><th>權重</th></tr></thead><tbody>')
        for v in r["rows"]:
            out.append('<tr><td>'+escape(v["code"])+(' '+escape(v["name"]) if v["name"] else '')+'</td><td>'+format(v["shares"],",d")+'</td>'+
                       ''.join('<td>'+fmt(v[k],k=="weight")+'</td>' for k in ("cost","close","value","pnl","weight"))+'</tr>')
        out.append('</tbody></table></div>')
        from scripts.v51_portfolio_history import history,render_history
        out.append(render_history(history(r,data["stock_details"],data["signal_date"])))
    out.append('<p class="muted">關閉頁面後請勿依賴瀏覽器保留試算。若使用共用電腦，請避免輸入私人持股。歷史價格情境不是實際持股績效；未提供產業集中度或正式績效。</p></main></body></html>')
    return "".join(out).encode("utf-8")
