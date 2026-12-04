"""Offline corporate action gap inventory, anchored to accepted V107H evidence.

Parsed windows are not complete event coverage. Field presence is not economics.
"""
import argparse
from collections import Counter,defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
from scripts import v107_matched_notice_trend_study as h
from scripts import v51_expanded_cash_evidence as a
from scripts import v51_cash_action_evidence as cash
from scripts import v51_action_receipt_review as receipt
from scripts.v51_cash_gap_diagnostics import period_report

p=h.p
require=p.require
PARENT_SHA="5936af56d5151ecf448980c6e5cac0f8b9f582deb75047b23241f3b03cbf81f1"
EXPECTED={("twse","ex"):1216,("twse","reduction"):815,("tpex","ex"):1216,("tpex","reduction"):1216}
FIELDS={"cash":receipt.CASH,"prior_close":cash.PREV,"reference_price":cash.REF,
        "bonus_shares":cash.BONUS,"subscription_shares":cash.RIGHTS,"share_exchange":receipt.SHARES}

def parent_gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V107H_PARENT_SHA")
    r=h.g.e.prior.decode(raw)
    require(r["status"]=="V107H_RETROSPECTIVE_MATCHED_TREND_STUDY_COMPLETE"
        and r["authenticated_snapshot_passes"]==2 and r["snapshot_stock_series"]==1533
        and r["matched_notice_stock_series"]==1398 and r["snapshot_sha256"]==h.g.SNAPSHOT_HASH
        and r["session_sha256"]==h.g.PIN and r["calendar_sha256"]==h.g.f.EXPECTED_HASH
        and r["matched_pairs_by_state"]=={"ATTENTION_OBSERVED_LOOKBACK":4972,
        "SCHEDULED_DISPOSITION_CANDIDATE":959,"POST_SCHEDULE_OBSERVATION":686,
        "OVERLAPPING_SCHEDULE_CANDIDATES":101}
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==r["http_requests"]==0
        and r["model_release"]=="BLOCKED","V107H_PARENT_GATE")

def gap_inventory(calendar,records):
    require(calendar==sorted(set(calendar)) and bool(calendar),"CALENDAR")
    rows=[]
    for m,k in EXPECTED:
        scoped=[r for r in records if r[:2]==(m,k)]
        for d in calendar:
            day=date.fromisoformat(d)
            statuses=sorted({st for _,_,lo,hi,st in scoped if lo<=day<=hi})
            if "parsed_in_period" in statuses:continue
            rows.append({"market":m,"kind":k,"date":d,"receipt_statuses":statuses,
                "status":"REQUESTED_NOT_CLEANLY_PARSED" if statuses else "NOT_REQUESTED"})
    months=defaultdict(list)
    for x in rows:months[x["market"],x["kind"],x["date"][:7]].append(x["date"])
    return rows,[{"market":m,"kind":k,"month":mo,"gap_reference_sessions":len(ds),
        "first_gap":ds[0],"last_gap":ds[-1]} for (m,k,mo),ds in sorted(months.items())]

def replay(root,cal):
    old,records=a.baseline(root,cal)
    for i,(n,new,digest,source_digest) in enumerate(a.PINNED,1):
        old,proof=a.replay_new(root,cal,old,records,i)
        require(len(old)==n and proof["new_candidate_identities"]==new
            and proof["combined_candidate_sha256"]==digest
            and proof["candidate_identity_sha256"]==source_digest,"PINNED_BATCH")
    require(len(old)==8223 and hashlib.sha256(a.enc(sorted(old))).hexdigest()==a.FINAL_HASH,"EVENT_PIN")
    coverage=period_report(cal,records)
    require(coverage==proof["reference_session_windows"],"PERIOD_PARITY")
    for (m,k),n in EXPECTED.items():
        c=coverage[m][k]["reference_session_counts"]
        require(c.get("parsed_in_period")==n and c.get("not_in_requested_window",0)==0,"COVERAGE_PIN")
    return old,records,coverage

class FieldInventory:
    def __init__(self,identities):
        self.identities=set(identities);self.rows=defaultdict(set)
        self.schema=defaultdict(Counter);self.outside=Counter();self.ambiguous=Counter()
    def add(self,identity,row):
        if identity not in self.identities:
            self.outside[identity[0]+"/"+identity[3]]+=1;return
        group=identity[0]+"/"+identity[3]
        self.schema[group]["|".join(sorted(row))]+=1
        values=[]
        for field,aliases in FIELDS.items():
            try:raw=receipt.choose(row,aliases)
            except ValueError:
                self.ambiguous[group+"/"+field]+=1
                values.append(("AMBIGUOUS_ALIAS",None));continue
            if raw is None or str(raw).strip() in ("","-","--"):
                values.append(("MISSING",None))
            else:
                n=cash.number(raw)
                values.append(("NUMERIC_CANDIDATE" if n is not None else "OTHER_TEXT",str(raw)))
        self.rows[identity].add(tuple(values))
    def result(self):
        totals=defaultdict(Counter)
        for identity in sorted(self.identities):
            key=identity[0]+"/"+identity[3];c=totals[key];c["identity_count"]+=1
            vs=self.rows.get(identity,set())
            if not vs:c["no_callback_row"]+=1;continue
            c["with_callback_row"]+=1
            c["multiple_field_vectors"]+=int(len(vs)>1)
            for i,field in enumerate(FIELDS):
                vals={v[i] for v in vs}
                if len(vals)>1:bucket="FIELD_VARIANTS"
                else:bucket=next(iter(vals))[0]
                c[field+"/"+bucket]+=1
        for c in totals.values():
            require(c["identity_count"]==c["with_callback_row"]+c["no_callback_row"],"IDENTITY_CONSERVATION")
            for f in FIELDS:
                require(sum(v for k,v in c.items() if k.startswith(f+"/"))==c["with_callback_row"],"FIELD_CONSERVATION")
        return {"by_market_type":{k:dict(v) for k,v in sorted(totals.items())},
                "callback_schema_counts":{k:dict(v) for k,v in sorted(self.schema.items())},
                "callback_outside_frozen_union":dict(self.outside),"ambiguous_alias_counts":dict(self.ambiguous),
                "field_vectors_are_raw_text_not_resolved_economics":True}

def run(root,supplement,parent):
    root,parent=map(lambda x:Path(x).absolute(),(root,parent))
    require(parent.parent==root and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_ROOT")
    parent_gate(parent)
    cal,src=h.g.f.resolve_calendar(root,supplement)
    print("V108A FROZEN ACTION REPLAY START",flush=True)
    ids,records,coverage=replay(root,cal)
    gaps,months=gap_inventory(cal,records)
    require(len(gaps)==401 and all(x["market"]=="twse" and x["kind"]=="reduction"
        and x["status"]=="REQUESTED_NOT_CLEANLY_PARSED" for x in gaps),"GAP_PIN")
    print("V108A FIELD INVENTORY START",flush=True)
    inv=FieldInventory(ids)
    _,diag=a.collect_expanded(root,ids,on_action_row=inv.add)
    return {"status":"V108A_CORPORATE_ACTION_GAP_INVENTORY_COMPLETE","parent_report_sha256":PARENT_SHA,
        "event_identity_sha256":a.FINAL_HASH,"event_identities":len(ids),"calendar_sha256":h.g.f.EXPECTED_HASH,
        "calendar_supplement_directory":src,"reference_sessions":len(cal),"reference_session_windows":coverage,
        "gap_reference_sessions":len(gaps),"gap_months":months,"gap_dates":gaps,
        "field_inventory":inv.result(),"cash_receipt_diagnostics":diag,
        "no_data_response_not_proof_of_absence":True,"parsed_windows_not_proof_of_complete_coverage":True,
        "historical_announcement_vintage_verified":False,"historical_roster_verified":False,
        "corporate_action_coverage_verified":False,"shareholder_entitlement_verified":False,
        "adjusted_prices_generated":0,"approved_total_return_rows":0,"approved_training_rows":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path)
    args=ap.parse_args()
    require(args.output.absolute().parent==args.root.absolute() and args.output.suffix==".json"
        and not args.output.exists() and not args.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(args.root,args.supplement,args.parent)
    p.write_json(args.output,r)
    compact={k:v for k,v in r.items() if k not in ("gap_dates","reference_session_windows","field_inventory")}
    compact["field_inventory_by_market_type"]=r["field_inventory"]["by_market_type"]
    print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False));print(args.output)

if __name__=="__main__":main()
