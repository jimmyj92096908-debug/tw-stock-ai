"""Isolated financial repair overlay: exact original-row matches, never production."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_integrated_ridge_research import load_panel,FUND,PANEL_HASH,unique,finite,reject
from scripts.v51_repair_lineage_audit import digest,identity,check_flags,HASHES
from scripts.v51_issuer_depth import load_frozen_calendar

PATHS=(
 "v69-ytd-endpoint-reconstruction/v69-ytd-endpoint-20261129-235511-316495.json",
 "v71-q2-cashflow-recovery/20261130-000649-359559/v71-q2-recovery-report.json",
 "v72-isolated-financial-repair/v72-financial-repair-20261130-001050-818973.json",
 "v74-q2-financial-recovery/20261130-001953-545014/v74-financial-recovery-report.json",
 "v75-joint-factor-recovery/v75-joint-recovery-20261130-002401-405339.json",
 "v76-revenue-recovery/v76-revenue-recovery-20261130-002804-262314.json",
 "v77-revenue-source-recovery/v77-revenue-source-recovery-20261130-003219-253877.json",
 "v78-exact-revenue-recovery/v78-exact-revenue-recovery-20261130-003605-390156.json",
 "v79-raw-revenue-recovery/v79-raw-revenue-recovery-20261130-003922-512867.json",
 "v80-foreign-revenue-recovery/20261130-004311-208549/v80-foreign-revenue-report-20261130-004638-929226.json",
 "v81-annual-roe-recovery/v81-annual-roe-20261130-005019-026388.json",
 "v91-priority-roe-reconstruction/v91-roe-20261130-013134-958307.json",
)
REQUIRED={"market","stock_id","signal_date","factor","numeric_value","target_row_sha256",
          "research_only","approved_for_training","approved_for_live_use","trade_authorized"}
ALLOWED={FUND[2],FUND[4],FUND[5]}
BASE=(63219,62034,51577,49714,60103,57415)

def read(root,relative):
    p=root/relative
    if not p.is_file():
        return None,{"file":relative,"status":"NOT_FOUND"}
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("PATH_ESCAPE")
    a=p.stat()
    if not 0<a.st_size<=128*1024**2:
        raise ValueError("FILE_SIZE")
    raw=p.read_bytes()
    b=p.stat()
    if len(raw)!=a.st_size or a.st_size!=b.st_size or a.st_mtime_ns!=b.st_mtime_ns:
        raise ValueError("FILE_CHANGED")
    sha=hashlib.sha256(raw).hexdigest()
    if relative in HASHES and HASHES[relative]!=sha:
        raise ValueError("PINNED_FILE_DRIFT")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
    meta={"file":relative,"file_sha256":sha,"bytes":len(raw)}
    if not isinstance(obj,dict):
        return None,{**meta,"status":"UNSUPPORTED_ROOT"}
    payload=obj.get("payload",obj)
    if not isinstance(payload,dict):
        return None,{**meta,"status":"UNSUPPORTED_PAYLOAD"}
    meta["arrays"]={k:{"rows":len(v),"fields":sorted({f for r in v if isinstance(r,dict) for f in r})[:100]}
                    for k,v in payload.items() if isinstance(v,list)}
    if set(obj)!={"payload","payload_sha256"} or digest(payload)!=obj["payload_sha256"]:
        return None,{**meta,"status":"UNVERIFIED_ENVELOPE"}
    try:
        check_flags(payload)
    except ValueError:
        return None,{**meta,"status":"UNVERIFIED_FLAGS"}
    return payload,{**meta,"status":"SELF_HASH_VERIFIED_RESEARCH_ONLY",
                    "payload_sha256":obj["payload_sha256"],"source_panel_sha256":payload.get("source_panel_sha256")}

class Overlay:
    def __init__(self,*,allowed=None):
        self.allowed=ALLOWED if allowed is None else frozenset(allowed)
        self.rows=defaultdict(list)
        self.counts=Counter()
        self.sources=defaultdict(Counter)
        self.numeric=np.zeros(6,dtype=np.int64)
        self.base=np.zeros(6,dtype=np.int64)
        self.matched=set()
        self.accepted={}
        self.joint=Counter()
    def add(self,payload,source):
        for name,rows in payload.items():
            if not isinstance(rows,list):
                continue
            for r in rows:
                if not isinstance(r,dict) or not REQUIRED.issubset(r):
                    continue
                if r["factor"] not in self.allowed:
                    self.sources[source]["unsupported_factor"]+=1
                    continue
                try:
                    check_flags(r)
                    k=identity(r)
                    v=r["numeric_value"]
                    if type(v) not in (int,float) or not math.isfinite(v):
                        raise ValueError("VALUE")
                    if not isinstance(r["target_row_sha256"],str) or len(r["target_row_sha256"])!=64:
                        raise ValueError("HASH")
                    if k[1] in ("1589","1808"):
                        raise ValueError("EXCLUDED")
                except (ValueError,TypeError,KeyError):
                    self.sources[source]["rejected_candidate"]+=1
                    continue
                self.rows[k].append((source,r))
                self.sources[source]["candidate_records"]+=1
    def consume(self,k,row,x):
        valid=np.isfinite(x[3:])
        self.base+=valid
        z=valid.copy()
        if k in self.rows:
            self.matched.add(k)
            h=digest(row)
            prov=row["fundamental_provenance"]
            eligible=defaultdict(list)
            for source,r in self.rows[k]:
                c=self.sources[source]
                j=FUND.index(r["factor"])
                if valid[j]:
                    c["existing_numeric_not_overwritten"]+=1
                elif r["target_row_sha256"]!=h:
                    c["target_hash_mismatch"]+=1
                elif j in (1,2,5) and ("financial_quarter" not in r or r["financial_quarter"]!=prov["financial_quarter"]):
                    c["quarter_mismatch"]+=1
                elif j==4 and ("revenue_month" not in r or r["revenue_month"]!=prov["revenue_month"]):
                    c["month_mismatch"]+=1
                else:
                    eligible[j].append((source,r["numeric_value"]))
                    c["exact_missing_target_match"]+=1
            for j,items in eligible.items():
                if len({v for _,v in items})!=1:
                    self.counts["conflicting_cells_quarantined"]+=1
                    continue
                value=items[0][1]
                self.accepted[k+(FUND[j],)]=value
                z[j]=True
                self.counts["distinct_research_overlay_cells"]+=1
                self.counts["overlay_"+FUND[j]]+=1
                self.counts["duplicate_agreeing_records"]+=len(items)-1
        self.numeric+=z
        self.joint["base_fundamental_complete"]+=int(valid.all())
        self.joint["overlay_fundamental_complete"]+=int(z.all())
        self.joint["base_nine_numeric"]+=int(valid.all() and np.isfinite(x[:3]).all())
        self.joint["overlay_nine_numeric"]+=int(z.all() and np.isfinite(x[:3]).all())
    def report(self):
        for k in self.rows.keys()-self.matched:
            for source,_ in self.rows[k]:
                self.sources[source]["identity_unmatched"]+=1
        return {"counts":dict(self.counts),"per_source":dict(self.sources),
                "original_numeric_counts":dict(zip(FUND,map(int,self.base))),
                "potential_numeric_counts":dict(zip(FUND,map(int,self.numeric))),
                "joint_numeric_counts":dict(self.joint),
                "overlay_sha256":digest([[*k,v] for k,v in sorted(self.accepted.items())])}

def run(root,calendar):
    a=Overlay()
    reports=[]
    for p in PATHS:
        payload,meta=read(root,p)
        reports.append(meta)
        if payload is not None:
            a.add(payload,p)
    panel=load_panel(root,calendar,on_numeric=a.consume)
    if tuple(a.base)!=BASE or len(panel.seen)!=63291:
        raise ValueError("BASELINE_DRIFT")
    if a.sources[PATHS[-1]]["exact_missing_target_match"]!=44:
        raise ValueError("V91_LINEAGE_DRIFT")
    r=a.report()
    if int((a.numeric-a.base).sum())!=len(a.accepted):
        raise ValueError("OVERLAY_CONSERVATION")
    # No data values printed, persisted, or used for fit.
    return {"status":"FINANCIAL_RESEARCH_OVERLAY_AUDIT_COMPLETE","panel_sha256":PANEL_HASH,
            "panel_rows":len(panel.seen),"artifact_reports":reports,**r,
            "self_hash_not_independent_source_authentication":True,
            "original_values_overwritten":0,"research_overlay_in_memory_only":True,
            "historical_point_in_time_verified":False,"approved_training_rows":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,
            "http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,allow_nan=False))
