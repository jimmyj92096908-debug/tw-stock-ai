"""Recompute historical research diagnostics from the local owner report, not a live track record."""
import json
from pathlib import Path
from html import escape
from scripts.v51_mops_risk_audit import summarize,equivalent
from scripts.v51_daily_increment_research import read_bounded
from scripts.v51_full_scope_technical import _is_reparse

REPORT="v51-mops-risk-audit-20261201-100622103.json"
MODELS=("raw_price_training","partial_cash_overlay_training")

def verify(r):
    required={"status":"PAIRED_CASH_OVERLAY_RISK_DIAGNOSTIC_COMPLETE","model_fit_runs":8,
              "prior_research_metrics_reproduced":True,"partial_overlay_not_total_return":True,
              "true_prospective_holdout":False,"survivorship_bias_present":True,
              "complete_window_returns_subject_to_selection_bias":True,
              "risk_metrics_not_actual_portfolio":True,"missing_windows_not_imputed":True,
              "benchmark_is_same_prediction_cohort_not_market_index":True,
              "cost_scenario_not_actual_execution":True,"approved_total_return_rows":0,
              "model_release":"BLOCKED","production_neon_writes":0,"line_messages_sent":0}
    if any(type(r.get(k)) is not type(v) or r[k]!=v for k,v in required.items()):
        raise ValueError("RISK_REPORT_FLAGS")
    results=r["results"]
    if [(x["year"],x["horizon"]) for x in results]!=[("2025",5),("2025",20),("2026",5),("2026",20)]:
        raise ValueError("RISK_REPORT_PERIODS")
    out=[]
    for x in results:
        h=x["horizon"]
        records=x["window_records"]
        if set(records)!=set(MODELS) or set(x["risk_diagnostics"])!=set(MODELS):
            raise ValueError("RISK_REPORT_MODELS")
        dates=None
        for model in MODELS:
            rows=records[model]
            if not 0<=len(rows)<=260 or len(rows)!=x["scheduled_windows"]:
                raise ValueError("RISK_REPORT_WINDOW_COUNT")
            keys=[(a["signal_date"],a["exit_date"],a["missing_labels"],a["benchmark_overlay_gross"]) for a in rows]
            if any(not a[0].startswith(x["year"]) or not a[1].startswith(x["year"]) for a in keys):
                raise ValueError("RISK_REPORT_WINDOW_DATE")
            if dates is not None and keys!=dates:
                raise ValueError("RISK_REPORT_COHORT")
            dates=keys
            recomputed=summarize(rows,h)
            if not equivalent(recomputed,x["risk_diagnostics"][model]):
                raise ValueError("RISK_REPORT_PARITY")
            if recomputed["complete_windows"]!=x["models"][model]["complete_windows"]:
                raise ValueError("RISK_REPORT_COUNTS")
            out.append({"year":x["year"],"horizon":h,"model":model,**recomputed})
    return out

def load(root):
    root=Path(root)
    p=root/REPORT
    if any(_is_reparse(x) for x in (p,root,*root.parents)):
        raise ValueError("RISK_REPORT_PATH")
    return verify(json.loads(read_bounded(p,8*1024*1024)))

def pct(v):
    return "—" if v is None else format(v*100,"+.2f")+"%"

def render(rows):
    out=['<h2>歷史研究績效控制中心</h2><div class="notice">歷史回測，非真實交易或前瞻績效。由本機既有報告逐期重算；未獨立認證原始報告。部分現金股利情境並非完整總報酬，存在存續者及完整窗口選擇偏誤。</div>',
         '<p>每邊滑價10 bps，含既有手續費／稅費情境。比較基準為同研究母體等權，非加權指數。回撤僅計算完整窗口邊界；缺漏窗口跳過，不是完整曆年投資績效。</p>',
         '<div class="scroll"><table><thead><tr><th>年／持有期</th><th>研究模型</th><th>完整／預定</th><th>複利</th><th>基準複利</th><th>邊界回撤</th><th>窗口勝率</th></tr></thead><tbody>']
    for r in rows:
        s=r["slippage_bps_per_side"]["10"]
        a=s["strategy_complete_window_sequence"]
        b=s["same_cohort_equal_weight_complete_window_sequence"]
        label="原始價格訓練" if r["model"]==MODELS[0] else "部分現金股利訓練"
        out.append("<tr><td>"+escape(r["year"])+"／"+str(r["horizon"])+"日</td><td>"+label+"</td><td>"+str(r["complete_windows"])+"／"+str(r["scheduled_windows"])+"</td><td>"+pct(a["compound"])+"</td><td>"+pct(b["compound"])+"</td><td>"+pct(a["max_drawdown"])+"</td><td>"+pct(a["win_rate"])+"</td></tr>")
    out.append('</tbody></table></div><h3>交易成本敏感度（2026年20日完整窗口）</h3><div class="scroll"><table><thead><tr><th>每邊滑價</th><th>原始價格訓練</th><th>部分現金股利訓練</th></tr></thead><tbody>')
    current=[r for r in rows if r["year"]=="2026" and r["horizon"]==20]
    for slip in ("0","10","25","50"):
        out.append("<tr><td>"+slip+" bps</td>"+''.join("<td>"+pct(r["slippage_bps_per_side"][slip]["strategy_complete_window_sequence"]["compound"])+"</td>" for r in current)+"</tr>")
    out.append('</tbody></table></div><p>不提供未驗證的年化 Sharpe、日最大回撤或上漲機率。正式前瞻績效尚未成立。</p>')
    return "".join(out)
