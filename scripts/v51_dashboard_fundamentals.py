"""Optional first-observed fundamental display, never a model feature update."""
from collections import Counter
from datetime import date,datetime,time,timezone,timedelta
from decimal import Decimal
from html import escape
import re

TW=timezone(timedelta(hours=8))
SCHEMAS={
    "income":("official_quarterly_income_observations",
        "basic_eps_ytd_ntd,eps_outlier_suppressed,net_income_ytd_thousands_ntd"),
    "balance":("official_balance_sheet_observations",
        "assets_thousands_ntd,liabilities_thousands_ntd,equity_thousands_ntd,current_assets_thousands_ntd,current_liabilities_thousands_ntd,accounting_identity_verified"),
    "revenue":("official_revenue_observations",
        "reported_revenue_thousands_ntd,reported_yoy_pct")}
def cutoff(signal):
    d=date.fromisoformat(signal)
    if d.isoformat()!=signal or d.weekday()>=5:
        raise ValueError("FUNDAMENTAL_DATE")
    return datetime.combine(d,time(13,30),TW)

def sql(kind):
    table,cols=SCHEMAS[kind]
    # Do not resolve simultaneous conflicting revisions by arbitrary hash order.
    return f"""WITH eligible AS (
       SELECT market,stock_id,period_end,first_observed_at,payload_sha256,{cols},
          dense_rank() OVER (PARTITION BY market,stock_id
            ORDER BY period_end DESC,first_observed_at DESC) AS latest
       FROM public.{table}
       WHERE stock_id=ANY(%s::text[]) AND first_observed_at<=%s
         AND period_end<=%s
    ) SELECT * FROM eligible WHERE latest=1 ORDER BY market,stock_id LIMIT 4001"""

def fetch_rows(url,details,signal):
    if not url or not 1<=len(details)<=2500:
        raise ValueError("FUNDAMENTAL_INPUT")
    # Import only in explicitly enabled mode; no dependency for offline dashboard.
    import psycopg
    from psycopg.rows import dict_row
    stamp=cutoff(signal)
    with psycopg.connect(url,connect_timeout=15,row_factory=dict_row,
                         options="-c default_transaction_read_only=on") as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute("SET LOCAL statement_timeout='25000ms'")
                cur.execute("SELECT clock_timestamp() AS now, current_setting('transaction_read_only') AS ro")
                state=cur.fetchone()
                if state["ro"]!="on" or state["now"]<stamp:
                    raise ValueError("FUNDAMENTAL_READ_ONLY_GATE")
                out={}
                for k in SCHEMAS:
                    cur.execute(sql(k),(sorted(details),stamp,stamp.date()))
                    out[k]=cur.fetchall()
    return out

def fetch(url,details,signal):
    return assemble(details,signal,fetch_rows(url,details,signal))

def numeric(v):
    if v is None:
        return None
    if not isinstance(v,Decimal) or not v.is_finite() or abs(v)>Decimal("1e25"):
        raise ValueError("FUNDAMENTAL_NUMERIC")
    return v

def admitted(details,signal,rows):
    stamp=cutoff(signal)
    out={}
    for kind in SCHEMAS:
        seq=rows[kind]
        if not isinstance(seq,list) or len(seq)>4000:
            raise ValueError("FUNDAMENTAL_ROW_BOUND")
        by={}
        for r in seq:
            s,m=r["stock_id"],r["market"]
            if s not in details or m not in ("twse","tpex"):
                raise ValueError("FUNDAMENTAL_IDENTITY")
            if details[s]["market"]!=m:
                # Do not join a previous market identity.
                continue
            period,seen=r["period_end"],r["first_observed_at"]
            sha=str(r["payload_sha256"]).strip()
            if (s in by or type(period) is not date or not isinstance(seen,datetime)
                or seen.tzinfo is None or seen.utcoffset() is None
                or not period<=seen.astimezone(TW).date()<=stamp.date()
                or seen>stamp or not re.fullmatch(r"[0-9a-f]{64}",sha)):
                raise ValueError("FUNDAMENTAL_PROVENANCE")
            by[s]=r
        out[kind]=by
    return out

def assemble(details,signal,rows):
    by=admitted(details,signal,rows)
    result={}
    for s in details:
        data={}
        for k in SCHEMAS:
            r=by[k].get(s)
            if r is None:
                continue
            v={"period":r["period_end"].isoformat(),"first_seen":r["first_observed_at"].astimezone(TW).isoformat()}
            if k=="income":
                if type(r["eps_outlier_suppressed"]) is not bool:
                    raise ValueError("FUNDAMENTAL_EPS_FLAG")
                v.update(eps_ytd=None if r["eps_outlier_suppressed"] else numeric(r["basic_eps_ytd_ntd"]),
                         net_ytd=numeric(r["net_income_ytd_thousands_ntd"]))
            elif k=="revenue":
                v.update(revenue=numeric(r["reported_revenue_thousands_ntd"]),yoy=numeric(r["reported_yoy_pct"]))
            else:
                a,l,e,ca,cl=(numeric(r[n]) for n in ("assets_thousands_ntd","liabilities_thousands_ntd","equity_thousands_ntd","current_assets_thousands_ntd","current_liabilities_thousands_ntd"))
                if (r["accounting_identity_verified"] is True and a is not None and a>0
                    and l is not None and l>=0 and e is not None):
                    v.update(assets=a,liabilities=l,equity=e,debt_ratio=l/a*100,
                             current_ratio=ca/cl if ca is not None and ca>=0 and cl is not None and cl>0 else None)
                else:
                    # Invalid balance data cannot contribute a ratio.
                    continue
            data[k]=v
        result[s]=data
    return result

def attach(data,observed):
    details=data["stock_details"]
    if set(details)!=set(observed):
        raise ValueError("FUNDAMENTAL_COHORT")
    counts=Counter()
    for s,r in observed.items():
        details[s]["fundamentals"]=r
        counts.update(r.keys())
        counts["all_three"]+=int(set(r)==set(SCHEMAS))
    data["fundamental_coverage"]={k:counts[k] for k in (*SCHEMAS,"all_three")}
    data["fundamental_coverage"]["cohort"]=len(details)
    data["fundamental_coverage"]["database_writes"]=0

def render_fundamentals(data):
    out=["<h2>基本面與估值研究</h2>"]
    if data is None:
        return out[0]+"<p>尚未啟用唯讀財報介接。</p>"
    out.append("<p>只使用訊號日13:30以前已首次觀測的官方版本。首次觀測時間不是公司公告時間；不納入目前雙模型。</p>")
    fields={"revenue":("月營收",(("revenue","月營收（千元）"),("yoy","營收年增率（%）"))),
            "income":("季度累計損益",(("eps_ytd","年初累計 EPS（元）"),("net_ytd","年初累計淨利（千元）"))),
            "balance":("資產負債",(("assets","資產（千元）"),("liabilities","負債（千元）"),("equity","權益（千元）"),("debt_ratio","負債／資產（%）"),("current_ratio","流動比率（倍）")))}
    for k,(label,cols) in fields.items():
        r=data.get(k)
        out.append("<h3>"+label+"</h3>")
        if r is None:
            out.append("<p>無符合時間與品質條件的資料。</p>")
            continue
        out.append("<p class=\"muted\">期間："+escape(r["period"])+" · 首次觀測："+escape(r["first_seen"])+"</p><div class=\"grid\">")
        for f,title in cols:
            v=r.get(f)
            out.append('<div class="tile">'+title+'<span class="value">'+("—" if v is None else format(v,",.2f"))+'</span></div>')
        out.append("</div>")
    out.append("<p>TTM EPS、ROE、自由現金流：尚無經驗證的完整口徑，不提供估算值。本益比、股價淨值比另以官方估值報表呈現（如已介接）。金融業與其他報表口徑可能缺漏。</p>")
    return "".join(out)
