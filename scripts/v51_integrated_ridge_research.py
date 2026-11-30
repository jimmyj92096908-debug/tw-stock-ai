"""Pinned 21-factor retrospective comparison, with no production approval."""
import argparse
import codecs
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import numpy as np
from scripts.v51_paired_ridge_research import Cohorts,PAIR_COUNTS,RAW_HASH,ADJ_HASH,TRANSITION_HASH,HORIZONS,ic,ranks
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_raw_factor_snapshot import FIELDS
from scripts.v51_adaptive_ridge_research import net

PANEL="v51-institutional-incremental/v51-21-factor-research-panel-20261128-173613-740590.json"
PANEL_HASH="2c64a01647caf6c5ed270f00c30a5aacad23adbfd94e0a053baad7d80ad999e0"
PANEL_SIZE=309208378
N=63291
FUND=("debt_to_equity_pct","eps_ttm_ytd_arithmetic_proxy","operating_cash_flow_ttm_ntd_candidate",
      "pe_ratio_research_candidate","revenue_yoy_pct","roe_ttm_pct_candidate")
CHIP=("institutional_imbalance_20","institutional_net_shares_20","institutional_turnover_shares_20")
MODELS={"technical12":list(range(12)),"technical_chip15":list(range(15)),
        "technical_fundamental18":list(range(12))+list(range(15,21)),"integrated21":list(range(21))}
EXPECTED_NUMERIC=(63143,63143,63143,63219,62034,51577,49714,60103,57415)

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:
            raise ValueError("DUPLICATE_JSON_KEY")
        d[k]=v
    return d

def finite(s):
    v=float(s)
    if not math.isfinite(v):
        raise ValueError("NONFINITE")
    return v

def reject(s):
    raise ValueError("NONFINITE_JSON")

class Stream:
    def __init__(self,f):
        self.f=f
        self.buf=""
        self.pos=0
        self.eof=False
        self.size=0
        self.sha=hashlib.sha256()
        self.utf=codecs.getincrementaldecoder("utf-8-sig")()
        self.dec=json.JSONDecoder(object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
    def fill(self):
        self.buf=self.buf[self.pos:]
        self.pos=0
        if self.eof:
            return
        b=self.f.read(262144)
        self.size+=len(b)
        if self.size>PANEL_SIZE:
            raise ValueError("SIZE_LIMIT")
        self.sha.update(b)
        self.eof=not b
        self.buf+=self.utf.decode(b,final=self.eof)
    def peek(self):
        while True:
            while self.pos<len(self.buf) and self.buf[self.pos] in " \t\r\n":
                self.pos+=1
            if self.pos<len(self.buf):
                return self.buf[self.pos]
            if self.eof:
                return ""
            self.fill()
    def take(self,c):
        if self.peek()!=c:
            raise ValueError("JSON_SYNTAX")
        self.pos+=1
    def value(self):
        self.peek()
        self.buf=self.buf[self.pos:]
        self.pos=0
        while True:
            if len(self.buf)>16*1024**2:
                raise ValueError("VALUE_LIMIT")
            try:
                v,end=self.dec.raw_decode(self.buf)
            except json.JSONDecodeError:
                if self.eof:
                    raise
            else:
                if (end==len(self.buf) and self.eof) or (end<len(self.buf) and self.buf[end] in " \t\r\n,]}:"):
                    self.pos=end
                    return v
                if self.eof:
                    raise ValueError("VALUE_BOUNDARY")
            self.fill()

def stream_panel(f,receive):
    r=Stream(f)
    r.take("{")
    seen=set()
    summary=None
    while True:
        k=r.value()
        if k not in ("summary","price_source_receipts","private_integrated_rows") or k in seen:
            raise ValueError("PANEL_ROOT")
        seen.add(k)
        r.take(":")
        if k=="private_integrated_rows":
            r.take("[")
            if r.peek()!="]":
                while True:
                    receive(r.value())
                    if r.peek()=="]":
                        break
                    r.take(",")
            r.take("]")
        else:
            v=r.value()
            if k=="summary":
                summary=v
            elif not isinstance(v,list) or len(v)!=39:
                raise ValueError("RECEIPT_SHAPE")
        if r.peek()=="}":
            break
        r.take(",")
    r.take("}")
    if r.peek() or seen!={"summary","price_source_receipts","private_integrated_rows"}:
        raise ValueError("PANEL_END")
    return summary,r.size,r.sha.hexdigest()

def numeric(v):
    if v is None:
        return float("nan")
    if type(v) not in (int,float) or not math.isfinite(v):
        raise ValueError("FACTOR_TYPE")
    return float(v)

class Panel:
    def __init__(self,calendar,*,on_numeric=None):
        self.on_numeric=on_numeric
        self.index={d:i for i,d in enumerate(calendar)}
        self.rows={}
        self.seen=set()
        self.counts=Counter()
        self.numeric=np.zeros(9,dtype=np.int64)
        self.flags=Counter()
        self.dates=Counter()
    def consume(self,row):
        m,s,d=(row[k] for k in ("market","stock_id","signal_date"))
        if m not in ("twse","tpex","TWSE","TPEX") or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s):
            raise ValueError("IDENTITY")
        m=m.lower()
        k=(m,s,d)
        if k in self.seen:
            raise ValueError("DUPLICATE_IDENTITY")
        self.seen.add(k)
        self.dates[d]+=1
        for f in ("approved_for_live_use","approved_for_training","trade_authorized"):
            if row[f] is not False:
                raise ValueError("UNEXPECTED_APPROVAL")
        prov=row["fundamental_provenance"]
        for f in ("historical_publication_verified","historical_vintage_verified","signal_time_verified"):
            if type(prov[f]) is not bool:
                raise ValueError("PROVENANCE_TYPE")
            self.flags[f+"_true"]+=int(prov[f])
        fund=row["fundamental_research_candidates"]
        chip=row["institutional_research_candidate"]
        if not isinstance(fund,dict) or set(fund)!=set(FUND) or (chip is not None and set(chip)!=set(CHIP)):
            raise ValueError("FACTOR_SCHEMA")
        x=np.array([numeric(chip[f]) if chip is not None else float("nan") for f in CHIP]+
                   [numeric(fund[f]) for f in FUND])
        self.numeric+=np.isfinite(x)
        if self.on_numeric is not None:
            self.on_numeric(k,row,x.copy())
        if s in ("1589","1808"):
            self.counts["excluded_scope"]+=1
        elif d not in self.index:
            self.counts["signal_not_reference_session"]+=1
        elif not np.isfinite(x).all():
            self.counts["missing_extra_factor"]+=1
        else:
            dates=row["institutional_source_dates"]
            # Explicit date alignment only; this is not publication/vintage proof.
            if not isinstance(dates,list) or len(dates)!=20 or not all(isinstance(t,str) and t in self.index and t<=d for t in dates) or len(set(dates))!=20:
                self.counts["unverified_chip_dates"]+=1
            else:
                self.rows[k]=x
                self.counts["complete_extra_factors"]+=1

def load_panel(root,calendar,*,on_numeric=None):
    p=root/PANEL
    before=p.stat()
    if before.st_size!=PANEL_SIZE:
        raise ValueError("PINNED_PANEL_SIZE")
    panel=Panel(calendar,on_numeric=on_numeric)
    with p.open("rb") as f:
        summary,size,sha=stream_panel(f,panel.consume)
    after=p.stat()
    if (size!=PANEL_SIZE or sha!=PANEL_HASH or before.st_mtime_ns!=after.st_mtime_ns
        or before.st_size!=after.st_size or len(panel.seen)!=N or tuple(panel.numeric)!=EXPECTED_NUMERIC
        or not isinstance(summary,dict) or summary.get("integrated_rows")!=N
        or summary.get("model_release")!="BLOCKED"):
        raise ValueError("PINNED_PANEL")
    return panel

def label(series,i,h):
    if i+h>=len(series):
        return float("nan")
    w=series[i+1:i+h+1]
    return float(w[-1,1])/float(w[0,0])-1 if np.all(w>0) else float("nan")

def cross_rank(x):
    # Same feature-eligible cohort for all variants; never use outcomes to rank factors.
    if x.ndim!=2 or not x.shape[0] or not x.shape[1] or not np.isfinite(x).all():
        raise ValueError("RANK_INPUT")
    n=len(x)
    # ranks() returns zero-based midranks. Center at (n-1)/2,
    # not n/2, so even constant features map to exactly zero.
    return np.column_stack([(2*ranks(x[:,j])+1-n)/n for j in range(x.shape[1])])

def fit(days,start,h,cols):
    c=21+HORIZONS.index(h)
    blocks=[a for i,a in sorted(days.items()) if i+h<start]
    blocks=[a[np.isfinite(a[:,c])] for a in blocks]
    blocks=[a for a in blocks if len(a)]
    n=sum(len(a) for a in blocks)
    if len(blocks)<8 or n<1000:
        return None
    x=np.concatenate([a[:,cols] for a in blocks])
    y=np.clip(np.concatenate([a[:,c] for a in blocks]),-.5,.5)
    mean=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mean)/std
    w=np.linalg.solve(z.T@z+2*np.eye(len(cols)),z.T@(y-y.mean()))
    return mean,std,w,float(y.mean()),n,len(blocks)

def evaluate(days,calendar,start,end,h):
    models={k:fit(days,start,h,v) for k,v in MODELS.items()}
    if any(v is None for v in models.values()):
        return {"status":"INSUFFICIENT_TRAINING_DATES_OR_ROWS"}
    col=21+HORIZONS.index(h)
    # Sparse panel dates, greedy nonoverlap, fixed before observing outcomes.
    scheduled=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not scheduled or i>scheduled[-1]+h):
            scheduled.append(i)
    result={}
    for name,cols in MODELS.items():
        mean,std,w,b,n,nd=models[name]
        scores=[]
        gross=[]
        excess=[]
        counts=Counter()
        for i in scheduled:
            a=days[i]
            y=a[:,col]
            valid=np.isfinite(y)
            p=(a[:,cols]-mean)/std@w+b
            if not np.isfinite(p).all():
                raise ValueError("PREDICTION")
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(p)*.2))]
            counts["prediction_rows"]+=len(y)
            counts["missing_labels"]+=int((~valid).sum())
            counts["selected_rows"]+=len(selected)
            counts["selected_missing_labels"]+=int((~valid[selected]).sum())
            v=ic(p[valid],y[valid])
            if v is not None:
                scores.append(v)
            if valid.all():
                counts["complete_windows"]+=1
                g=float(y[selected].mean())
                gross.append(g)
                excess.append(g-float(y.mean()))
            else:
                counts["incomplete_windows"]+=1
        avg=lambda a:float(np.mean(a)) if len(a) else None
        result[name]={"training_rows":n,"training_dates":nd,"counts":dict(counts),
                      "ic_windows":len(scores),"mean_rank_ic":avg(scores),
                      "mean_raw_gross_complete_windows":avg(gross),
                      "mean_raw_excess_complete_windows":avg(excess),
                      "mean_net_10bps_each_way_complete_windows":avg([net(g,10) for g in gross])}
    return {"status":"EXPLORATORY_FIT_COMPLETE","scheduled_windows":len(scheduled),
            "signal_dates":[calendar[i] for i in scheduled],"models":result}

def load_joined(root,calendar,key):
    panel=load_panel(root,calendar)
    c=Cohorts(calendar)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=c.price)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    groups=defaultdict(list)
    paired=Counter()
    joined=Counter()
    def receive(raw,adj):
        m,s,d=raw[:3]
        paired[m]+=1
        k=(m,s,d)
        if k not in panel.rows:
            return
        x=np.concatenate((np.asarray(adj[3],dtype=float),panel.rows.pop(k)))
        if len(x)!=21 or not np.isfinite(x).all():
            raise ValueError("JOIN_VECTOR")
        i=panel.index[d]
        y=[label(c.bars[m,s],i,h) for h in HORIZONS]
        groups[i].append((k,np.concatenate((x,y))))
        joined[m]+=1
    proof=reference_run(root,calendar,key,on_pair=receive)
    if (dict(paired)!=PAIR_COUNTS or proof["paired_raw_vector_sha256"]!=RAW_HASH
        or proof["reference_scenario_vector_sha256"]!=ADJ_HASH or proof["applied_reference_sha256"]!=TRANSITION_HASH):
        raise ValueError("PINNED_PAIR")
    c.bars.clear()
    if sum(joined.values())+len(panel.rows)!=panel.counts["complete_extra_factors"]:
        raise ValueError("JOIN_CONSERVATION")
    days={}
    small=0
    for i,rows in groups.items():
        if len(rows)<10:
            small+=len(rows)
            continue
        a=np.stack([v for k,v in sorted(rows,key=lambda r:r[0])])
        a[:,:21]=cross_rank(a[:,:21])
        days[i]=a
    return days,{"panel_sha256":PANEL_HASH,
            "panel_rows":len(panel.seen),"panel_numeric_counts":dict(zip(CHIP+FUND,map(int,panel.numeric))),
            "panel_dispositions":dict(panel.counts),"panel_provenance_true_counts":dict(panel.flags),
            "panel_signal_dates_by_year":dict(Counter(d[:4] for d in panel.dates)),
            "joined_counts":dict(joined),"unmatched_complete_panel_rows":len(panel.rows),
            "small_cohort_rows_excluded":small,"experiment_rows":sum(len(a) for a in days.values()),
            "experiment_dates":len(days),"experiment_dates_by_year":dict(Counter(calendar[i][:4] for i in days)),
            "factor_fields":list(FIELDS)+list(CHIP)+list(FUND)}

def run(root,calendar,key):
    days,meta=load_joined(root,calendar,key)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**evaluate(days,calendar,start,end,h)})
    return {"status":"INTEGRATED_RIDGE_EXPLORATORY_REPLAY_COMPLETE",**meta,"results":results,
            "same_complete_feature_cohort":True,"cross_sectional_rank_transform":True,
            "minimum_train_dates":8,"minimum_train_rows":1000,"fixed_ridge_lambda":2,
            "training_labels_exit_strictly_before_test":True,"no_missing_value_imputation":True,
            "raw_price_labels_only":True,"original_panel_not_latest_reconstruction":True,
            "historical_point_in_time_verified":False,"survivorship_bias_present":True,
            "test_years_previously_examined":True,"true_prospective_holdout":False,
            "complete_window_returns_subject_to_selection_bias":True,
            "cost_scenario_not_actual_execution":True,"approved_training_rows":0,
            "approved_total_return_rows":0,"production_neon_writes":0,
            "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
