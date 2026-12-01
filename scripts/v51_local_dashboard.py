"""Private, read-only loopback dashboard for the first V5.1 research bundle."""
import argparse
from collections import Counter
import hashlib
from hmac import compare_digest
from html import escape
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from pathlib import Path
import secrets
import webbrowser
from scripts.v51_daily_bundle import read_marker,file_meta
from scripts.v51_daily_bundle_review import review
from scripts.v51_daily_increment_research import (
    SIGNAL,LAG,seed_report,verify_states,load_frozen_calendar,validate_manifest,
    read_bounded,secret_from_key,LIMIT)
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_mops_daily_score import digest
from scripts.v51_research_settlement import selections
from scripts.v51_stock_detail import stock_details,render_stock
from scripts.v51_dashboard_quotes import enrich
from scripts.v51_portfolio import render_portfolio,parse_form,portfolio,MAX_BODY
from scripts.v51_holdings_ledger import Ledger

def snapshot(root,path,secret,calendar,manifest,prior_chip,*,with_details=False,with_quotes=False):
    records=[]
    health=review(root,path,secret,calendar,manifest,prior_chip,on_verified_records=records.extend if with_details else None)
    marker=read_marker(root,path,secret)
    meta=file_meta(root,path,MAX_STATE+100)
    if meta["sha256"]!=health["completion_marker_sha256"]:
        raise ValueError("DASHBOARD_MARKER_DRIFT")
    ref=marker["artifacts"]["archive"]
    raw=read_bounded(root/ref["file"],MAX_STATE+100)
    if hashlib.sha256(raw).hexdigest()!=ref["sha256"]:
        raise ValueError("DASHBOARD_ARCHIVE_DRIFT")
    archive=open_state(raw,secret)
    scores=archive["scores"]
    cohort,_=selections(scores)
    if (digest(scores)!=health["recomputed_scores_sha256"]
        or len(cohort)!=health["counts"]["joined_rows"]
        or dict(Counter(m for m,s in cohort))!=health["joined_by_market"]
        or read_marker(root,path,secret)!=marker
        or file_meta(root,path,MAX_STATE+100)!=meta):
        raise ValueError("DASHBOARD_SCORE_DRIFT")
    data={"signal_date":health["signal_date"],"chip_reference_date":health["chip_reference_date"],
            "counts":health["counts"],"joined_by_market":health["joined_by_market"],
            "scores":scores,"research_only":True,"trade_authorized":False,
            "model_release":"BLOCKED","prospective_holdout_started":False,
            "source_independently_verified":False}
    if with_details:
        data["stock_details"]=stock_details(records,archive["feature_rows"],scores,health["signal_date"])
        if with_quotes:
            from scripts.v51_daily_partial_recovery import REPORT
            # First bundle recovery reuses the original seven archived source receipts.
            enrich(data["stock_details"],(root/REPORT).with_suffix(""),archive["source_receipts"],health["signal_date"])
    return data

def partial_snapshot(root,secret,calendar,manifest,prior_chip,*,with_details=False,with_quotes=False):
    from scripts.v51_daily_partial_recovery import REPORT,verify_partial
    path=root/REPORT
    report=json.loads(read_bounded(path,LIMIT))
    archive_path,_,records,_=verify_partial(root,path.with_suffix(""),secret,calendar,manifest,prior_chip,report)
    raw=read_bounded(archive_path,MAX_STATE+100)
    if hashlib.sha256(raw).hexdigest()!=report["archive_ciphertext_sha256"]:
        raise ValueError("DASHBOARD_PARTIAL_ARCHIVE_DRIFT")
    archive=open_state(raw,secret)
    scores=archive["scores"]
    cohort,_=selections(scores)
    if (digest(scores)!=report["research_scores_sha256"]
        or len(records)!=report["technical_rows"] or len(cohort)!=report["joined_rows"]
        or sum(map(len,scores.values()))!=report["research_score_rows"]
        or dict(Counter(m for m,s in cohort))!=report["joined_by_market"]):
        raise ValueError("DASHBOARD_PARTIAL_SCORE_DRIFT")
    data={"signal_date":SIGNAL,"chip_reference_date":LAG,
            "counts":{"technical_rows":len(records),"joined_rows":len(cohort),
                      "score_rows":sum(map(len,scores.values())),"next_chip_rows":None},
            "joined_by_market":report["joined_by_market"],"scores":scores,
            "partial_bundle":True,"research_only":True,"trade_authorized":False,
            "model_release":"BLOCKED","prospective_holdout_started":False,
            "source_independently_verified":False}
    if with_details:
        data["stock_details"]=stock_details(records,archive["feature_rows"],scores,SIGNAL)
        if with_quotes:
            enrich(data["stock_details"],path.with_suffix(""),archive["source_receipts"],SIGNAL)
    return data

CSS="""*{box-sizing:border-box}body{margin:0;background:#0d1729;color:#e4edf5;font:15px system-ui,sans-serif;line-height:1.6}
main{max-width:1100px;margin:auto;padding:24px}header{border-bottom:1px solid #31435a;padding-bottom:18px}
h1{font-size:26px;margin:0;color:#eff8ff}h2{font-size:19px}p{margin:8px 0}
.muted{color:#9cacc0}.notice{border-left:3px solid #f2bb64;padding:12px;background:#19263a;margin:18px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}
.tile,details{background:#142239;border:1px solid #263b50;border-radius:12px;padding:16px}
.value{font-size:25px;color:#77d9cf;font-weight:650;display:block}details{margin:16px 0}summary{cursor:pointer;font-weight:600}
.scroll{overflow:auto;max-height:440px;margin-top:12px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;text-align:left}
a{color:#77d9cf}form{margin:14px 0}input,button{font:inherit;padding:8px;border-radius:6px}th,td{padding:8px;border-bottom:1px solid #283b50;white-space:nowrap}th{position:sticky;top:0;background:#142239}
@media(max-width:520px){main{padding:14px}h1{font-size:22px}.tile{padding:12px}}
"""

def render(data=None):
    parts=['<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>台股 AI 研究中心</title><style>',CSS,
           '</style></head><body><main><header><h1>台股 AI 研究中心</h1><p class="muted">V5.1 · 本機唯讀 · 20 交易日模型</p></header>',
           '<div class="notice">研究用途，正式模型仍為 BLOCKED。評分不是上漲機率、預期報酬率或買賣指令；尚未有正式前瞻績效。</div>']
    if data is None:
        parts.append('<h2>尚無經驗收的每日成果</h2><p>預覽模式，不顯示虛構股票、分數或績效。</p>')
    else:
        if (data.get("research_only") is not True or data.get("trade_authorized") is not False
            or data.get("model_release")!="BLOCKED" or data.get("prospective_holdout_started") is not False):
            raise ValueError("DASHBOARD_RELEASE_GUARD")
        partial=data.get("partial_bundle",False)
        if type(partial) is not bool or (data["counts"]["next_chip_rows"] is None)!=partial:
            raise ValueError("DASHBOARD_PARTIAL_STATUS")
        if partial:
            parts.append('<div class="notice"><strong>部分完成：今日研究評分已驗證</strong><p>12月1日評分採用11月30日法人資料；12月1日法人續接尚未完成。未產生完整成果憑證，禁止下一交易日續接及正式績效結算。</p></div>')
        parts.append('<p>訊號日期：'+escape(data["signal_date"])+' · 法人參考日期：'+escape(data["chip_reference_date"])+'</p><div class="grid">')
        c=data["counts"]
        for title,n in (("技術因子",c["technical_rows"]),("雙模型共同母體",c["joined_rows"]),
                        ("研究評分筆數",c["score_rows"]),("次日法人因子",c["next_chip_rows"]),
                        ("上市評分",data["joined_by_market"].get("twse",0)),
                        ("上櫃評分",data["joined_by_market"].get("tpex",0))):
            parts.append('<div class="tile">'+title+'<span class="value">'+('尚未取得' if n is None else str(int(n)))+'</span></div>')
        if "fundamental_coverage" in data:
            n=data["fundamental_coverage"]["all_three"]
            parts.append('<div class="tile">基本面三來源共同股票<span class="value">'+str(n)+'</span></div>')
        parts.append('</div><h2>雙模型研究排名</h2><p class="muted">依封存原始排名排列，非交易推薦。展開表格可查看完整名單。</p>')
        selections(data["scores"])
        if data.get("stock_details"):
            parts.append('<p><a href="?portfolio">持股損益與集中度分析</a></p>')
            parts.append('<form method="get"><label for="stock">股票代號查詢</label> <input id="stock" name="stock" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" required> <button type="submit">查看個股</button></form>')
        for name,rows in data["scores"].items():
            parts.append('<details><summary>'+escape(name)+' · '+str(len(rows))+' 檔</summary><div class="scroll"><table><thead><tr><th>排名</th><th>市場</th><th>代號</th><th>研究評分</th><th>前20%</th></tr></thead><tbody>')
            for r in rows:
                code=escape(r["stock_id"])
                if r["stock_id"] in data.get("stock_details",{}):
                    name=data["stock_details"][r["stock_id"]].get("quote_name")
                    label=code+(" "+escape(name) if name else "")
                    code='<a href="?stock='+code+'">'+label+'</a>'
                parts.append('<tr><td>'+str(r["rank"])+'</td><td>'+("上市" if r["market"]=="twse" else "上櫃")+'</td><td>'+code+'</td><td>'+format(r["research_score"],".8g")+'</td><td>'+("是" if r["top20pct"] else "—")+'</td></tr>')
            parts.append('</tbody></table></div></details>')
    if data is not None and "historical_risk" in data:
        from scripts.v51_performance_center import render
        parts.append(render(data["historical_risk"]))
    parts.append('<h2>績效與風險</h2><p>20 交易日結算尚未完成。勝率、實際報酬、最大回撤、Sharpe ratio 與上漲機率均不提供虛構值。</p><p class="muted">原始來源、上市資格及公司行動完整性尚未獨立認證。僅限本機，不提供下單、資料庫更新或 LINE 推播。</p></main></body></html>')
    return "".join(parts).encode("utf-8")

def allowed(path,host,expected_host,token):
    return host==expected_host and compare_digest(path.encode("utf-8"),("/"+token).encode("utf-8"))

def route_page(path,host,expected_host,token,page,data=None,ledger=None):
    base,sep,query=path.partition("?")
    if not allowed(base,host,expected_host,token):
        return None
    if not sep or not query:
        return page
    if query=="portfolio" and data is not None and data.get("stock_details"):
        return render_portfolio(data,CSS,ledger_enabled=ledger is not None)
    if query=="portfolio-saved" and ledger is not None and data is not None and data.get("stock_details"):
        try:
            rows,version,_=ledger.latest()
            return render_portfolio(data,CSS,result=portfolio(rows,data["stock_details"]) if rows else None,ledger_enabled=True,saved_version=version)
        except (ValueError,OSError):
            return render_portfolio(data,CSS,ledger_enabled=True,ledger_error=True)
    if len(query)!=10 or not query.startswith("stock=") or not query[6:].isascii() or not query[6:].isdigit():
        return None
    code=query[6:]
    if data is None or code not in data.get("stock_details",{}):
        return None
    return render_stock(data,code,CSS)

def handler(page,token,data=None,ledger=None):
    class LocalHandler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            host="127.0.0.1:"+str(self.server.server_port)
            body=route_page(self.path,self.headers.get("Host"),host,token,page,data,ledger)
            if body is None:
                self.send_error(404)
                return
            self.send_page(body)
        def send_page(self,body):
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            host="127.0.0.1:"+str(self.server.server_port)
            base,sep,query=self.path.partition("?")
            if (query not in ("portfolio","portfolio-save") or (query=="portfolio-save" and ledger is None)
                or not allowed(base,self.headers.get("Host"),host,token)
                or data is None or not data.get("stock_details")):
                self.send_error(404)
                return
            if self.headers.get("Origin")!="http://"+host:
                self.send_error(403)
                return
            if (self.headers.get("Transfer-Encoding") is not None
                or self.headers.get_content_type()!="application/x-www-form-urlencoded"
                or len(self.headers.get_all("Content-Length",[]))!=1):
                self.send_error(400)
                return
            try:
                n=int(self.headers["Content-Length"])
                if not 0<n<=MAX_BODY:
                    raise ValueError("PORTFOLIO_BODY")
                self.connection.settimeout(5)
                raw=self.rfile.read(n)
                if len(raw)!=n:
                    raise ValueError("PORTFOLIO_BODY")
                rows=parse_form(raw)
                result=portfolio(rows,data["stock_details"])
            except (ValueError,UnicodeError,TimeoutError):
                self.send_page(render_portfolio(data,CSS,error=True,ledger_enabled=ledger is not None))
                return
            version=None
            if query=="portfolio-save":
                try:
                    version=ledger.save(rows)
                except (ValueError,OSError):
                    self.send_page(render_portfolio(data,CSS,result=result,ledger_enabled=True,ledger_error=True))
                    return
            self.send_page(render_portfolio(data,CSS,result=result,ledger_enabled=ledger is not None,saved_version=version))
    return LocalHandler

def serve(page,data=None,ledger=None):
    token=secrets.token_urlsafe(32)
    with HTTPServer(("127.0.0.1",0),handler(page,token,data,ledger)) as server:
        url="http://127.0.0.1:"+str(server.server_port)+"/"+token
        # No token or private score rows printed in logs.
        if not webbrowser.open(url):
            raise RuntimeError("DASHBOARD_BROWSER_OPEN_FAILED")
        print("LOCAL DASHBOARD OPENED; Ctrl+C to close. No remote access.",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group()
    modes.add_argument("--preview",action="store_true")
    modes.add_argument("--partial-research",action="store_true")
    p.add_argument("--enable-holdings-ledger",action="store_true")
    p.add_argument("--with-valuation",action="store_true")
    p.add_argument("--health-only",action="store_true")
    fm=p.add_mutually_exclusive_group()
    fm.add_argument("--with-fundamentals",action="store_true")
    fm.add_argument("--save-fundamentals-cache",action="store_true")
    fm.add_argument("--use-fundamentals-cache",action="store_true")
    names=("root","calendar-supplement","vault","manifest","seed-report","chip-report","marker")
    for n in names:
        p.add_argument("--"+n,type=Path)
    a=p.parse_args()
    if a.preview:
        if a.health_only or a.enable_holdings_ledger or a.with_valuation or a.with_fundamentals or a.save_fundamentals_cache or a.use_fundamentals_cache or any(getattr(a,n.replace("-","_")) for n in names):
            p.error("Preview takes no private inputs")
        return serve(render())
    if any(getattr(a,n.replace("-","_")) is None for n in names[:-1]):
        p.error("Authenticated dashboard requires private inputs")
    if a.partial_research:
        if a.marker is not None:
            p.error("Partial mode cannot accept a completion marker")
        if list(a.root.glob("v51-daily-complete-20261201-*.v51seed")):
            p.error("Completion marker exists; use authenticated full mode")
    elif a.marker is None:
        p.error("Full dashboard requires completion marker")
    if a.health_only and (a.with_fundamentals or a.save_fundamentals_cache):
        p.error("Health-only requires offline fundamental mode")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)+[LAG]
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    proof=seed_report(a.seed_report)
    report=json.loads(read_bounded(a.chip_report,LIMIT))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        _,prior_chip=verify_states(a.root,secret,calendar,proof,report)
        if a.partial_research:
            data=partial_snapshot(a.root,secret,calendar,manifest,prior_chip,with_details=True,with_quotes=True)
        else:
            data=snapshot(a.root,a.marker,secret,calendar+[SIGNAL],manifest,prior_chip,with_details=True,with_quotes=True)
        if a.with_fundamentals or a.save_fundamentals_cache or a.use_fundamentals_cache:
            from scripts.v51_dashboard_fundamentals import fetch_rows,assemble,attach
            from scripts.v51_fundamental_cache import save,load,path_for
            import os
            details=data["stock_details"]
            signal=data["signal_date"]
            try:
                if a.use_fundamentals_cache:
                    observed=load(a.root,secret,details,signal)
                    mode="FUNDAMENTAL CACHE OFFLINE"
                else:
                    if a.save_fundamentals_cache and os.path.lexists(path_for(a.root,signal)):
                        raise ValueError("FUNDAMENTAL_CACHE_EXISTS")
                    url=os.getenv("DATABASE_URL","")
                    if not url:
                        raise ValueError("FUNDAMENTAL_DATABASE_URL_REQUIRED")
                    try:
                        rows=fetch_rows(url,details,signal)
                    finally:
                        del url
                    if a.save_fundamentals_cache:
                        observed=save(a.root,secret,details,signal,rows)
                        mode="FUNDAMENTAL CACHE SEALED"
                    else:
                        observed=assemble(details,signal,rows)
                        mode="FUNDAMENTAL READ ONLY"
                attach(data,observed)
            except Exception:
                raise RuntimeError("FUNDAMENTAL_IMPORT_OR_CACHE_BLOCKED") from None
            print(mode+":",json.dumps(data["fundamental_coverage"],ensure_ascii=False),flush=True)
        if a.with_valuation:
            from scripts.v51_dashboard_valuation import attach_saved
            attach_saved(a.root,data)
            print("VALUATION OFFLINE:",json.dumps(data["valuation_coverage"],ensure_ascii=False),flush=True)
        if a.health_only:
            from scripts.v51_daily_readiness import health
            print("DAILY READINESS:",json.dumps(health(data),ensure_ascii=False,allow_nan=False),flush=True)
            return
        from scripts.v51_performance_center import REPORT as RISK_REPORT,load as load_risk
        import os
        if os.path.lexists(a.root/RISK_REPORT):
            data["historical_risk"]=load_risk(a.root)
        page=render(data)
        ledger=Ledger(a.root,secret) if a.enable_holdings_ledger else None
    finally:
        del secret
    serve(page,data,ledger)

if __name__=="__main__":
    main()
