"""Gap-reset technical research over authenticated snapshot; aggregate output only."""
import argparse
from collections import Counter
import hashlib
import json
from math import isfinite
from pathlib import Path

from scripts.v51_research_snapshot import verify, NAME, BASELINE, enc
from scripts.v51_issuer_depth import load_frozen_calendar, EXPECTED_HASH
from src.technical_indicators import compute_indicators, MA_WINDOWS

SNAPSHOT_HASH="aa8f0430c4089728db2c3b5fd56ddc30a98b78f51327c63a08ed140e9a8b7968"
FIELDS=tuple(f"ma{x}" for x in MA_WINDOWS)+("rsi14","volume_ma5","volume_ma20","atr14")

class Accumulator:
    def __init__(self,calendar):
        if not calendar or calendar!=sorted(set(calendar)):
            raise ValueError("REFERENCE")
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.current=[]
        self.previous=None
        self.stats={m:{"rows":0,"issuers":0,"segments":0,"gap_resets":0,
                      "zero_volume_rows":0,"all_13_available":0,"latest_all_13_available":0,
                      "available":Counter({k:0 for k in FIELDS}),
                      "latest_available":Counter({k:0 for k in FIELDS})} for m in BASELINE}
        self.sha=hashlib.sha256()

    def consume(self,row):
        m,s,d,signature=row
        k=(m,s,d)
        if self.previous is not None and k<=self.previous:
            raise ValueError("ORDER")
        same=self.previous is not None and k[:2]==self.previous[:2]
        gap=same and self.index[d]!=self.index[self.previous[2]]+1
        if not same or gap:
            self.flush()
            self.stats[m]["issuers"]+=int(not same)
            self.stats[m]["gap_resets"]+=int(gap)
        o,h,l,c,v=map(int,signature.split(","))
        self.stats[m]["zero_volume_rows"]+=int(v==0)
        self.current.append({"market":m,"stock_id":s,"trade_date":d,
                             "open":o/10000,"high":h/10000,"low":l/10000,"close":c/10000,"volume":v})
        self.previous=k

    def flush(self):
        if not self.current:
            return
        m=self.current[0]["market"]
        stats=self.stats[m]
        stats["segments"]+=1
        output=compute_indicators(self.current)
        if len(output)!=len(self.current):
            raise ValueError("INDICATOR_COUNT")
        for src,row in zip(self.current,output):
            if any(row[k]!=src[k] for k in ("market","stock_id","trade_date")):
                raise ValueError("INDICATOR_IDENTITY")
            stats["rows"]+=1
            latest=row["trade_date"]==self.calendar[-1]
            complete=True
            values=[]
            for k in FIELDS:
                x=row[k]
                if x is None:
                    complete=False
                    values.append(None)
                    continue
                if not isfinite(x) or x<0 or k=="rsi14" and x>100:
                    raise ValueError("INDICATOR_RANGE")
                stats["available"][k]+=1
                if latest:
                    stats["latest_available"][k]+=1
                values.append(round(x,10))
            stats["all_13_available"]+=int(complete)
            stats["latest_all_13_available"]+=int(complete and latest)
            self.sha.update(enc([row["market"],row["stock_id"],row["trade_date"],values])+b"\n")
        self.current.clear()

def analyze(path,key,calendar,expected,expected_hash):
    acc=Accumulator(calendar)
    # No raw row or aggregate is released before the footer and pinned digest pass.
    footer=verify(path,key,calendar,expected,on_row=acc.consume)
    if footer["rows_sha256"]!=expected_hash:
        raise ValueError("FROZEN_SNAPSHOT_DIGEST")
    acc.flush()
    if {m:r["rows"] for m,r in acc.stats.items()}!=expected:
        raise ValueError("TECHNICAL_ROW_CONSERVATION")
    return {"status":"RAW_TECHNICAL_RESEARCH_COMPLETE","input_sha256":footer["rows_sha256"],
            "indicator_output_rounded_10dp_sha256":acc.sha.hexdigest(),"fields":list(FIELDS),
            "markets":acc.stats,"reset_on_missing_reference_session":True,"uses_current_and_past_only":True,
            "raw_unadjusted_ohlcv":True,"zero_volume_rows_retained":True,"corporate_actions_verified":False,
            "volume_basis_verified":False,"historical_listing_verified":False,"point_in_time_verified":False,
            "approved_training_rows":0,"approved_total_return_rows":0,"production_neon_writes":0,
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
        report=analyze(a.root/NAME,key,calendar,BASELINE,SNAPSHOT_HASH)
        print(json.dumps({**report,"reference_sha256":EXPECTED_HASH},indent=2,allow_nan=False))
    finally:
        del key
