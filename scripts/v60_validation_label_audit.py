"""Trace missing validation outcomes to exact saved OHLCV paths, without refitting."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_probability_calibration import schedule
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse

EXPECTED={5:(37,14,43,36,0),20:(11,1,52,10,0)}
def path_defects(series,i,h,calendar):
    if i+h>=len(series) or len(series)!=len(calendar) or series.shape!=(len(calendar),3):
        raise ValueError("GAP_PATH_SHAPE")
    out=[]
    for j in range(i+1,i+h+1):
        o,c,v=map(int,series[j])
        if min(o,c,v)<=0:
            reason="ABSENT_OR_ALL_ZERO" if o==c==v==0 else "NONPOSITIVE_STORED_COMPONENT"
            out.append({"date":calendar[j],"reason":reason,"open":o,"close":c,"volume":v,
                        "entry_session":j==i+1,"exit_session":j==i+h})
    if not out:
        raise ValueError("GAP_LABEL_WITHOUT_PATH_DEFECT")
    return out

class Audit:
    def __init__(self,calendar):
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.panel=Panel(calendar)
        self.missing=defaultdict(list)
        self.details=None
    def receive(self,m,s,d,source,x,y):
        self.panel.receive(m,s,d,source,x,y)
        if d.startswith(("2025","2026")):
            i=self.index[d]
            for h,v in zip((5,20),y):
                if not np.isfinite(v):
                    self.missing[h,i].append((m,s))
    def complete(self,j,_available):
        calendar=self.calendar
        start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
        split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
        days={i:None for i,v in self.panel.groups.items() if len(v)//17>=10}
        reports=[]
        for h in (5,20):
            val=schedule(days,start,split,h)
            test=schedule(days,split,len(calendar),h)
            records=[]
            for i in val+test:
                for m,s in self.missing[h,i]:
                    records.append({"market":m,"stock_id":s,"signal_date":calendar[i],
                        "horizon":h,"exit_date":calendar[i+h],
                        "defects":path_defects(j.c.bars[m,s],i,h,calendar)})
            vn=sum(len(self.missing[h,i]) for i in val)
            tn=sum(len(self.missing[h,i]) for i in test)
            vc=sum(not self.missing[h,i] for i in val)
            if (len(val),vc,vn,len(test),tn)!=EXPECTED[h] or len(records)!=vn+tn:
                raise ValueError("GAP_PRIOR_PARITY")
            reports.append({"horizon":h,"validation_windows":len(val),"complete_validation_windows":vc,
                "missing_validation_labels":vn,"diagnostic_windows":len(test),"missing_diagnostic_labels":tn,
                "unique_affected_securities":len({(r["market"],r["stock_id"]) for r in records}),
                "unique_defective_security_sessions":len({(r["market"],r["stock_id"],d["date"]) for r in records for d in r["defects"]}),
                "defect_occurrences":dict(Counter(d["reason"] for r in records for d in r["defects"])),
                "entry_or_exit_affected_labels":sum(any(d["entry_session"] or d["exit_session"] for d in r["defects"]) for r in records),
                "missing_labels_by_market":dict(Counter(r["market"] for r in records)),
                "affected_windows":sorted({r["signal_date"] for r in records}),"records":records})
        self.details=reports

def run(root,calendar,key):
    a=Audit(calendar)
    proof=join_run(root,calendar,key,on_lag1=a.receive,on_complete_audit=a.complete)
    _,meta=a.panel.finish(proof)
    if a.details is None or meta["research_rows"]!=TOTAL or meta["small_cohort_excluded_rows"]!=0:
        raise ValueError("GAP_PANEL")
    return {"status":"V60_VALIDATION_LABEL_PATH_AUDIT_COMPLETE",**meta,"results":a.details,
        "stored_path_defects_not_proof_of_exchange_suspension_or_missing_official_data":True,
        "cross_horizon_records_can_overlap":True,"no_imputed_prices":True,"no_label_repairs":True,
        "no_policy_selection":True,"model_fit_runs":0,"approved_training_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("GAP_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("GAP_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps({**r,"results":[{k:v for k,v in x.items() if k!="records"} for x in r["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
