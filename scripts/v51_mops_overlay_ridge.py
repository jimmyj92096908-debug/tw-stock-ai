"""Paired fixed Ridge outcome-overlay sensitivity; research only."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import fit,MODELS,net,ic
from scripts.v51_mops_strict_overlay import BINDING_PIN,EXPECTED,MAX_BINDING
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json

PINS={5:"9779ac5084e430c452ed67878ad95dbeff02abfa7155a5589125ed8d740880cb",
      20:"368ec5b781314324e6648620bd3cbbe66f5165a090098cac9ffed5afb1103c78"}
COLS=MODELS["technical_chip15"]

def load_overlay(report,calendar):
    if report["prior_binding_rows_sha256"]!=BINDING_PIN or report["feature_sha256"]!=FEATURE_SHA:
        raise ValueError("OVERLAY_PROVENANCE")
    index={d:i for i,d in enumerate(calendar)}
    out={}
    for h in (5,20):
        rows=report["overlay_rows"][str(h)]
        if len(rows)!=EXPECTED[h] or hashlib.sha256(enc(rows)).hexdigest()!=PINS[h]:
            raise ValueError("OVERLAY_HASH")
        for m,s,d,entry,end,event,cash,raw,scenario in rows:
            i=index[d]
            if m!="twse" or s in ("1589","1808") or entry!=calendar[i+1] or end!=calendar[i+h] or not entry<event<=end:
                raise ValueError("OVERLAY_WINDOW")
            a,b,c=(Fraction(*v) for v in (cash,raw,scenario))
            k=(m,s,d,h)
            if k in out or a<=0 or c<=b:
                raise ValueError("OVERLAY_VALUE")
            out[k]=(float(b),float(c))
    return out

def patch_label(raw,pair):
    if not math.isfinite(raw) or not math.isclose(raw,pair[0],rel_tol=0,abs_tol=1e-12) or not math.isfinite(pair[1]) or pair[1]<=pair[0]:
        raise ValueError("RAW_OUTCOME_DRIFT")
    return pair[1]

class PairedPanel(Panel):
    def __init__(self,calendar,overlay):
        super().__init__(calendar)
        self.overlay=overlay
        self.edits=defaultdict(list)
        self.seen=set()
    def receive(self,m,s,d,source,x,y):
        i=self.index[d]
        row=len(self.groups.get(i,()))//17
        super().receive(m,s,d,source,x,y)
        for j,h in enumerate((5,20)):
            k=(m,s,d,h)
            if k in self.overlay:
                if k in self.seen:
                    raise ValueError("DUPLICATE_OVERLAY")
                self.seen.add(k)
                self.edits[i].append((row,15+j,patch_label(y[j],self.overlay[k])))
    def finish_pair(self,proof):
        raw,meta=super().finish(proof)
        if self.seen!=set(self.overlay):
            raise ValueError("OVERLAY_JOIN_CONSERVATION")
        corrected=dict(raw)
        retained=Counter()
        for i,edits in self.edits.items():
            if i not in raw:
                continue
            a=raw[i].copy()
            for row,col,value in edits:
                a[row,col]=value
                retained[(5,20)[col-15]]+=1
            if not np.array_equal(a[:,:15],raw[i][:,:15]) or not np.array_equal(np.isfinite(a[:,15:]),np.isfinite(raw[i][:,15:])):
                raise ValueError("COHORT_CHANGED")
            corrected[i]=a
        return raw,corrected,{**meta,"overlay_join_counts":{str(h):EXPECTED[h] for h in EXPECTED},
                            "overlay_retained_counts":{str(h):retained[h] for h in EXPECTED}}

def evaluate_pair(raw,corrected,calendar,start,end,h,*,risk_audit=False):
    models={"raw_price_training":fit(raw,start,h,COLS),
            "partial_cash_overlay_training":fit(corrected,start,h,COLS)}
    if len({v[-2:] for v in models.values()})!=1:
        raise ValueError("TRAIN_COHORT_MISMATCH")
    col=15+(5,20).index(h)
    schedule=[]
    for i in sorted(raw):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):
            schedule.append(i)
    records={k:[] for k in models}
    for i in schedule:
        a=raw[i]
        y=a[:,col]
        z=corrected[i][:,col]
        valid=np.isfinite(y)
        for k,(mu,std,w,b,_,_) in models.items():
            p=(a[:,COLS]-mu)/std@w+b
            if not np.isfinite(p).all():
                raise ValueError("PRED_NONFINITE")
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            r={"signal_date":calendar[i],"prediction_rows":len(y),
               "missing_labels":int((~valid).sum()),"selected_missing_labels":int((~valid[selected]).sum()),
               "raw_ic":ic(p[valid],y[valid]),"overlay_ic":ic(p[valid],z[valid]),
               "raw_net":None,"overlay_net":None,"overlay_excess":None}
            if valid.all():
                r.update(raw_net=net(float(y[selected].mean()),10),
                         overlay_net=net(float(z[selected].mean()),10),
                         overlay_excess=float(z[selected].mean()-z.mean()))
            if risk_audit:
                r["exit_date"]=calendar[i+h]
                r["overlay_gross"]=float(z[selected].mean()) if valid.all() else None
                r["benchmark_overlay_gross"]=float(z.mean()) if valid.all() else None
            records[k].append(r)
    avg=lambda x:float(np.mean(x)) if x else None
    metrics={}
    for k,rows in records.items():
        metrics[k]={f"mean_{v}":avg([r[v] for r in rows if r[v] is not None])
                    for v in ("raw_ic","overlay_ic","raw_net","overlay_net","overlay_excess")}
        metrics[k].update(complete_windows=sum(r["overlay_net"] is not None for r in rows),
                          prediction_rows=sum(r["prediction_rows"] for r in rows),
                          missing_labels=sum(r["missing_labels"] for r in rows),
                          selected_missing_labels=sum(r["selected_missing_labels"] for r in rows))
    a,b=records.values()
    paired={v:avg([q[v]-p[v] for p,q in zip(a,b) if p[v] is not None and q[v] is not None])
            for v in ("raw_ic","overlay_ic","raw_net","overlay_net","overlay_excess")}
    result={"horizon":h,"first_test_signal":calendar[start],"last_test_reference":calendar[end-1],
            "last_permitted_training_signal":calendar[start-h-1],
            "training_rows":models["raw_price_training"][-2],"training_dates":models["raw_price_training"][-1],
            "scheduled_windows":len(schedule),"models":metrics,"paired_overlay_training_minus_raw_training":paired}
    if risk_audit:
        from scripts.v51_mops_risk_audit import summarize
        result["risk_diagnostics"]={k:summarize(rows,h) for k,rows in records.items()}
        result["window_records"]=records
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","overlay-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--risk-audit",action="store_true")
    p.add_argument("--prior-result",type=Path)
    a=p.parse_args()
    if a.risk_audit != (a.prior_result is not None):
        p.error("risk audit and prior result must be supplied together")
    if a.output.exists():
        raise ValueError("output exists")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    overlay=load_overlay(json.loads(read_bounded(a.overlay_report,MAX_BINDING)),calendar)
    panel=PairedPanel(calendar,overlay)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        proof=join_run(a.root,calendar,key,on_lag1=panel.receive)
    finally:
        del key
    raw,corrected,meta=panel.finish_pair(proof)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in (5,20):
            results.append({"year":year,**evaluate_pair(raw,corrected,calendar,start,end,h,risk_audit=a.risk_audit)})
    report={"status":"PAIRED_PARTIAL_CASH_OVERLAY_RIDGE_RESEARCH_COMPLETE",**meta,
            "results":results,"model_fit_runs":8,"fixed_ridge_lambda":2,"training_label_clip":[-.5,.5],
            "identical_feature_and_prediction_cohorts":True,"mature_labels_only_for_training":True,
            "partial_overlay_not_total_return":True,"unadjusted_outcomes_elsewhere_not_verified_zero_dividend":True,
            "test_years_previously_examined":True,"true_prospective_holdout":False,
            "survivorship_bias_present":True,"complete_window_returns_subject_to_selection_bias":True,
            "historical_publication_time_verified":False,"cash_entitlement_verified":False,
            "corporate_action_coverage_verified":False,"cost_scenario_not_actual_execution":True,
            "model_selected":False,"model_artifacts_persisted":0,"approved_training_rows":0,
            "approved_total_return_rows":0,"production_neon_writes":0,"line_messages_sent":0,"http_requests":0,
            "model_release":"BLOCKED"}
    if a.risk_audit:
        from scripts.v51_mops_risk_audit import verify_prior
        prior=json.loads(read_bounded(a.prior_result,MAX_BINDING))
        verify_prior(prior,report)
        report.update(status="PAIRED_CASH_OVERLAY_RISK_DIAGNOSTIC_COMPLETE",
                      prior_research_metrics_reproduced=True,
                      risk_metrics_not_actual_portfolio=True,
                      benchmark_is_same_prediction_cohort_not_market_index=True,
                      missing_windows_not_imputed=True)
    write_json(a.output,report)
    printable={**report,"results":[{k:v for k,v in r.items() if k!="window_records"} for r in results]}
    print(json.dumps(printable,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
