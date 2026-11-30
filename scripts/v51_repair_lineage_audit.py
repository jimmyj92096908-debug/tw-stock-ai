"""Pinned ROE repair lineage review and bounded cashflow artifact discovery.

No repairs are applied; canonical encodings are diagnostic, not a substitute
for source lineage or historical publication proof.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import numpy as np
from scripts.v51_integrated_ridge_research import load_panel,PANEL_HASH,unique,finite,reject
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_repair_payload_schema import PINS
from scripts.v51_fundamental_density_audit import REPAIR_PATHS,shape

HEX=re.compile(r"[0-9a-f]{64}")
V67="v67-cashflow-reconstruction/v67-cashflow-reconstruction-20261129-234734-565343.json"
HASHES={**PINS,V67:"555b802d3f2f1443762bd42d99fa90fd580c9e129f77b28bad269beb6f450862"}
MAX_BYTES=128*1024**2

def digest(v,ascii_only=True,compact=True):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=ascii_only,
        separators=(",",":") if compact else (", ",": "),allow_nan=False).encode("utf-8")).hexdigest()

def fingerprints(v):
    return {f"{'ascii' if a else 'utf8'}_{'compact' if c else 'spaced'}":digest(v,a,c)
            for a in (True,False) for c in (True,False)}

def read_pinned(root,relative):
    p=root/relative
    if not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("PATH_ESCAPE")
    before=p.stat()
    if not 0<before.st_size<=MAX_BYTES:
        raise ValueError("SIZE_LIMIT")
    raw=p.read_bytes()
    after=p.stat()
    if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size:
        raise ValueError("FILE_CHANGED")
    if hashlib.sha256(raw).hexdigest()!=HASHES[relative]:
        raise ValueError("PINNED_FILE_DRIFT")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
    if set(obj)!={"payload","payload_sha256"} or not isinstance(obj["payload"],dict):
        raise ValueError("ENVELOPE")
    v=obj["payload"]
    check_flags(v)
    if not isinstance(obj["payload_sha256"],str) or not HEX.fullmatch(obj["payload_sha256"]):
        raise ValueError("DIGEST_FORMAT")
    modes=[k for k,h in fingerprints(v).items() if h==obj["payload_sha256"]]
    return v,{"file":relative,"embedded_digest_matching_encodings":modes,
              "embedded_digest_matches_tested_encoding":bool(modes)}

def check_flags(row):
    if row.get("research_only") is not True or any(row.get(k) is not False for k in
            ("approved_for_training","approved_for_live_use","trade_authorized")):
        raise ValueError("RESEARCH_FLAGS")

def identity(row):
    m,s,d=row["market"],row["stock_id"],row["signal_date"]
    if not isinstance(m,str) or m.lower() not in ("twse","tpex") or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s) or not isinstance(d,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",d):
        raise ValueError("IDENTITY")
    return m.lower(),s,d

class Lineage:
    def __init__(self,candidates,unresolved):
        self.rows={}
        self.counts=Counter()
        self.modes=defaultdict(Counter)
        self.flags=Counter()
        self.matched=set()
        for kind,rows in (("candidate",candidates),("unresolved",unresolved)):
            for row in rows:
                check_flags(row)
                k=identity(row)
                if k in self.rows or not isinstance(row.get("target_row_sha256"),str) or not HEX.fullmatch(row["target_row_sha256"]):
                    raise ValueError("TARGET_DUPLICATE_OR_HASH")
                if kind=="candidate":
                    v=row.get("numeric_value")
                    if type(v) not in (int,float) or not math.isfinite(v):
                        raise ValueError("ROE_VALUE")
                    for f in ("accounting_equivalence_verified","historical_publication_verified",
                              "historical_vintage_verified","income_period_basis_verified"):
                        if type(row.get(f)) is not bool:
                            raise ValueError("PROVENANCE_FLAG")
                        self.flags[f+"_true"]+=int(row[f])
                self.rows[k]=(kind,row)
    def consume(self,k,row,x):
        if k not in self.rows:
            return
        self.matched.add(k)
        kind,r=self.rows[k]
        self.counts[kind+"_identity_match"]+=1
        missing=not np.isfinite(x[8])
        same_quarter=r["financial_quarter"]==row["fundamental_provenance"]["financial_quarter"]
        self.counts[kind+("_original_missing" if missing else "_original_numeric")]+=1
        self.counts[kind+("_same_quarter" if same_quarter else "_quarter_mismatch")]+=1
        modes=[mode for mode,h in fingerprints(row).items() if h==r["target_row_sha256"]]
        for mode in modes:
            self.modes[kind][mode]+=1
        if modes:
            self.counts[kind+"_row_hash_match"]+=1
        if missing and same_quarter and modes:
            self.counts[kind+"_identity_quarter_missing_hash_match"]+=1
        if kind=="candidate" and not missing:
            self.counts["candidate_existing_value_equal"]+=int(math.isclose(float(x[8]),float(r["numeric_value"]),rel_tol=1e-9,abs_tol=1e-9))
    def report(self):
        for k,(kind,_) in self.rows.items():
            if k not in self.matched:
                self.counts[kind+"_identity_unmatched"]+=1
        return {"counts":dict(self.counts),"row_hash_encoding_matches":dict(self.modes),
                "candidate_provenance_true_counts":dict(self.flags)}

def discover(root):
    # Inspect file names and metadata only, including one nested directory level.
    names=[]
    folders=[]
    for p in root.iterdir():
        if p.is_dir() and re.match(r"v\d+[-_]",p.name.lower()) and any(t in p.name.lower() for t in ("cashflow","cash-flow","cash_flow","replay","reconstruction","recovery")):
            folders.append(p)
    if len(folders)>256:
        raise ValueError("FOLDER_LIMIT")
    for folder in folders:
        if not folder.resolve().is_relative_to(root.resolve()):
            raise ValueError("PATH_ESCAPE")
        for p in folder.glob("**/*.json"):
            if len(p.relative_to(folder).parts)>2 or not p.is_file():
                continue
            name=p.name.lower()
            if "cashflow" not in name and "cashflow" not in folder.name.lower() and not re.match(r"v(6[7-9]|7[0-9]|8[0-9])[-_]",name):
                continue
            if not p.resolve().is_relative_to(root.resolve()):
                raise ValueError("PATH_ESCAPE")
            names.append({"file":p.relative_to(root).as_posix(),"bytes":p.stat().st_size})
            if len(names)>256:
                raise ValueError("FILE_LIMIT")
    return sorted(names,key=lambda r:r["file"])

def run(root,calendar):
    v91,r91=read_pinned(root,REPAIR_PATHS[0])
    v94,r94=read_pinned(root,REPAIR_PATHS[1])
    v67,r67=read_pinned(root,V67)
    a=v91["private_roe_candidates"]
    b=v91["private_unresolved_roe"]
    if len(a)!=44 or len(b)!=4747 or len(v94["private_source_value_candidates"])!=0 or len(v67["private_cashflow_candidates"])!=0:
        raise ValueError("PINNED_COUNTS")
    l=Lineage(a,b)
    panel=load_panel(root,calendar,on_numeric=l.consume)
    prior=[]
    for r in v94["prior_recovery_reports"]:
        # Restrict to short relative report names and numeric coverage summaries.
        name=r.get("report")
        if not isinstance(name,str) or len(name)>512:
            raise ValueError("REPORT_NAME")
        summary=r.get("summary",{})
        prior.append({"report":name,"summary":{k:v for k,v in summary.items()
                    if type(v) in (int,float,bool) and len(k)<=128}})
    source=v91.get("source_panel_sha256")
    if not isinstance(source,str) or not HEX.fullmatch(source):
        raise ValueError("SOURCE_PANEL_DIGEST")
    return {"status":"REPAIR_LINEAGE_DIAGNOSTICS_COMPLETE","original_panel_sha256":PANEL_HASH,
            "original_panel_rows":len(panel.seen),"v91_source_panel_sha256":source,
            "v91_source_panel_matches_original_bytes":source==PANEL_HASH,
            "envelopes":[r91,r94,r67],"roe_lineage":l.report(),
            "v94_prior_recovery_report_references":prior,
            "cashflow_repair_file_inventory":discover(root),
            "matching_hash_encodings_are_diagnostic_only":True,
            "repair_values_joined":0,"original_values_overwritten":0,
            "historical_point_in_time_verified":False,"approved_training_rows":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,
            "http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,allow_nan=False))
