"""V113D.5 offline historical week features from authenticated Nov 30 states.

Reconstruct Nov 30 lagged join from pinned prior flow evidence, prove exact
legacy feature digest, then advance strictly one session at a time. The
continuation roster is narrower than the historical snapshot. No fitting,
future prediction, cache change, network access or production writes.
"""
import argparse
from collections import Counter
from datetime import date
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts import v113d41_week_source_resume as r
from scripts import v113d2_tail_factor_extension as e
from scripts import v51_continuation_seed as seed
from scripts import v51_daily_increment_research as daily
from scripts import v51_daily_queue_advance as queue
from scripts import v51_full_scope_technical as full
from scripts.v51_institutional_filtered_tail import prefix_verified
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_daily_chip_research import normalize

w=r.w;v=e.v;require=e.require
WEEK_SHA="271caf40d45b505a812be7c87817daaf6d3697177c43b5674cfd6e3ff462c712"
COUNTS=((1095,876,876,1085,786),(1096,879,879,1085,781),
        (1096,872,872,1088,772),(1095,871,871,1079,757),
        (1091,865,865,1074,768))
DATES=w.DATES
MARKETS=("twse","tpex")

def load_week(folder):
    x=v.c.b.a.pinned(folder/"report.json",WEEK_SHA,4*1024*1024)
    require(x["status"]=="V113D41_WEEK_SOURCE_CANDIDATES_COMPLETE"
        and x["prior_sha256"]==r.PRIOR_SHA and x["planned_source_jobs"]==x["verified_source_candidates"]==45
        and x["prior_receipts_replayed"]==14 and x["legacy_source_reused"]==1
        and x["http_request_attempts"]==30 and x["automatic_retries"]==0
        and x["old_receipts_unchanged"] is True and x["feature_recomputation_executed"] is False
        and x["trade_authorized"] is False and x["model_release"]=="BLOCKED"
        and all(x[k]==0 for k in ("model_fit_runs","actual_predictions_issued","approved_training_rows",
            "approved_total_return_rows","production_neon_writes","line_messages_sent","orders_submitted")),"WEEK_REPORT")
    require([r.key_of(z) for z in x["entries"]]==list(w.jobs()),"WEEK_ROSTER")
    out={day:{"prices":{},"affected":set(),"bodies":{}} for day in DATES}
    for row in x["entries"]:
        key=r.key_of(row);day,m,k=key
        path=folder/("-".join(key)+".receipt.json")
        rec=json.loads(w.read_bytes(path,65536).decode("utf-8-sig"))
        require(rec=={k:row[k] for k in r.FIELDS},"WEEK_RECEIPT")
        raw=w.receipt_body(path,key,rec)
        result=w.inspect(key,raw)
        require(all(row[k]==z for k,z in result.items()),"WEEK_PARSE_PARITY")
        if key==r.FLOW:require(row["prior_valid_arithmetic_digest_matched"] is True,"WEEK_FLOW_PARITY")
        if k=="institutional":
            out[day]["bodies"][m]=w.inst.decode(raw)
            n=COUNTS[DATES.index(day)][3+MARKETS.index(m)]
            require(result["rows"]==n,"WEEK_FLOW_COUNT")
            if day==DATES[0]:require(rec["raw_sha256"]==daily.BODY_PINS[m],"BOOTSTRAP_FLOW_PIN")
        elif k in ("quote","regular","full"):
            z=daily.parse_price(m,k,raw,signal=day)
            n=COUNTS[DATES.index(day)][("quote","regular","full").index(k)]
            require(len(z)==n,"WEEK_PRICE_COUNT")
            out[day]["prices"][m,k]=z
        else:
            found,status=w.tech.parse_actions(m,k,raw,expected_day=date.fromisoformat(day))
            require(status==result["status"],"WEEK_ACTION_PARITY")
            out[day]["affected"].update(found)
    return out

def discover_chip_report(root):
    found={}
    files=sorted(root.glob("v51-*.json"))
    require(len(files)<=10000,"REPORT_SCAN_LIMIT")
    for p in files:
        if not p.is_file() or v.p._is_reparse(p) or not 0<p.stat().st_size<=4*1024*1024:continue
        try:
            raw=w.read_bytes(p,4*1024*1024)
            x=json.loads(raw.decode("utf-8-sig"))
            if not isinstance(x,dict) or x.get("status")!="NEXT_LAGGED_CHIP_STATE_RESEARCH_COMPLETE":continue
            daily.verify_chip_report(x)
        except (ValueError,KeyError,TypeError,OSError):continue
        found[v.a.digest(x)]=x
    require(len(found)==1,"UNIQUE_AUTHENTICATED_CHIP_REPORT")
    return next(iter(found.values()))

def seed_proof():
    return {"technical_extension_sha256":seed.TECH_PIN,"historical_joined_feature_sha256":seed.JOIN_PIN,
        "historical_scores_sha256":seed.SCORE_PIN,"manifest_sha256":seed.MANIFEST_PIN,
        "technical_extension_rows":1486,"historical_joined_rows":1432,"historical_model_score_rows":2864}

def prior_sums(root,cal,capture):
    require(cal[-1]=="2026-11-27" and len(cal)==1216,"BASE_CALENDAR")
    extra=e.load_capture(root,capture);needed=cal[-20:];sums={}
    def receive(m,s,d,z):
        require(d==needed[-1] and (m,s) not in sums,"PRIOR_WINDOW")
        sums[m,s]=z
    win=Windows(needed,on_window=receive)
    prefix_verified(root,cal,needed[:14],on_bound=win.consume)
    template=w.inst.tpex_template(root)
    for m,(file_sha,body_sha,n) in full.CHIP_FILE_PINS.items():
        for day in needed[14:-1]:win.consume(m,day,extra[m][day])
        path=root/"v51-institutional-incremental"/(m+"-"+needed[-1]+".json.gz")
        sha,_,obj=full.read(path,root)
        require(sha==file_sha and obj["sha256"]==body_sha,"NOV27_FLOW_PIN")
        body,counts=full.new_chip(m,obj,template)
        require(counts["ARITHMETIC_MATCH"]==n,"NOV27_FLOW_COUNT")
        win.consume(m,needed[-1],body)
    require(all(win.days[m]==set(needed) and win.window_days[m]=={needed[-1]} for m in MARKETS),"PRIOR_WINDOW_COVERAGE")
    return sums

def seed_join(records,sums,source,cal):
    tech=[];chip=[]
    for item in records:
        m,s=item["market"],item["stock_id"];key=m,s
        require(key not in source["affected"],"SEED_ACTION_DRIFT")
        p=source["prices"]
        bar=p["twse","quote"].get(key) if m=="twse" else full.signal_bar(p["tpex","full"].get(key),p["tpex","regular"].get(key))
        require(bar is not None,"SEED_QUOTE_MISSING")
        scale=Fraction(*map(int,item["scale"]))
        expected=w.tech.extended_bar(bar,1,scale)
        last=item["adjusted"][-1]
        require(last==[DATES[0],*[expected[k] for k in ("open","high","low","close","volume")]],"SEED_QUOTE_DRIFT")
        o,_,_,c=w.tech.scaled_prices(bar)
        require(item["raw20"][-1]==[DATES[0],o,c,bar["volume"]],"SEED_RAW_QUOTE_DRIFT")
        tech.append([m,s,DATES[0],item["technical"]])
        # normalize uses only the positive-price mask and integer share volume.
        # Authenticated adjusted OHLC is positive iff original OHLC is positive.
        hist=item["adjusted"][-21:-1]
        require([a[0] for a in hist]==cal[-21:-1],"PRIOR_PRICE_WINDOW")
        if key in sums:
            z=normalize(np.asarray([[1,1,a[5]] for a in hist],dtype=np.int64),19,sums[key])
            if z is not None:chip.append([m,s,list(z)])
    joined=daily.join_features(tech,chip,signal=DATES[0])
    require(len(joined)==1432 and daily.digest(joined)==seed.JOIN_PIN,"NOV30_JOIN_PIN")
    return tech,chip,joined

def groups(day,lag,technical,chip,joined):
    out=[]
    for m in MARKETS:
        rows=[{"stock_id":s,"features":x} for market,s,x in joined if market==m]
        require(10<=len(rows)<=2000 and [z["stock_id"] for z in rows]==sorted({z["stock_id"] for z in rows}),"COHORT_KEYS")
        require(all(len(z["features"])==15 and np.isfinite(z["features"]).all() for z in rows),"COHORT_VALUES")
        out.append({"market":m,"date":day,"chip_source_date":lag,
            "technical_rows":sum(z[0]==m for z in technical),"normalized_prior_chip_rows":sum(z[0]==m for z in chip),
            "joined_feature_rows":len(rows),"feature_sha256":v.a.digest(rows),"rows":rows})
    return out

def advance_one(records,chip,state,source,cal,day):
    require(day in DATES[1:] and cal[-1]==DATES[DATES.index(day)-1],"ADVANCE_DATE")
    packed=[]
    technical,counts=daily.build_rows(records,source["prices"],source["affected"],cal,
        packed=packed,signal=day,lag=cal[-1])
    require(len(technical)==len(packed) and sum(sum(c.values()) for c in counts.values())==len(records),"TECH_CONSERVATION")
    joined=daily.join_features(technical,chip,signal=day)
    require(daily.coverage_gate(joined,chip),"COVERAGE_REVIEW")
    next_state,sums,report=queue.advance_queue(cal[-20:],day,state,source["bodies"])
    next_chip=queue.normalized_next(packed,sums,day)
    next_records=[seed.unzip_record(p) for p in packed]
    require(len(next_records)<=len(records),"STATE_ROSTER")
    return groups(day,cal[-1],technical,chip,joined),next_records,next_chip,next_state,{m:dict(c) for m,c in counts.items()}

def run(root,supplement,folder,capture,secret):
    sources=load_week(folder)
    cal=list(daily.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]=="2026-11-27","CALENDAR")
    chip_report=discover_chip_report(root)
    sums=prior_sums(root,cal,capture)
    cal=cal+[DATES[0]]
    records,chip,state=daily.verify_states(root,secret,cal,seed_proof(),chip_report,with_queue=True)
    technical,prior_chip,joined=seed_join(records,sums,sources[DATES[0]],cal)
    all_groups=groups(DATES[0],cal[-2],technical,prior_chip,joined)
    history=[{"date":DATES[0],"technical_state_rows":len(records),"joined_rows":len(joined),
        "next_normalized_chip_rows":len(chip),"legacy_join_exact_match":True}]
    print("V113D5",DATES[0],len(joined),"LEGACY_JOIN_EXACT",flush=True)
    for day in DATES[1:]:
        g,records,chip,state,counts=advance_one(records,chip,state,sources[day],cal,day)
        cal.append(day);all_groups.extend(g)
        n=sum(x["joined_feature_rows"] for x in g)
        history.append({"date":day,"technical_state_rows":len(records),"joined_rows":n,
            "next_normalized_chip_rows":len(chip),"extension_counts":counts})
        print("V113D5",day,n,"OFFLINE_FEATURES",flush=True)
    n=sum(g["joined_feature_rows"] for g in all_groups)
    require(len(all_groups)==10 and n==sum(z["joined_rows"] for z in history),"WEEK_FEATURE_CONSERVATION")
    return {"status":"V113D5_WEEK_OFFLINE_FEATURES_COMPLETE","week_source_sha256":WEEK_SHA,
        "prior_capture_sha256":e.CAPTURE_SHA,"initial_seed_records_sha256":daily.SEED_PIN,
        "initial_chip_ciphertext_sha256":daily.STATE_PIN,"feature_names":list(v.c.NAMES),
        "initial_join_exact_match":True,"source_candidates_replayed":45,"feature_rows":n,
        "previous_feature_cutoff":"2026-11-27","latest_common_feature_date":DATES[-1],
        "group_count":10,"groups":all_groups,"sessions":history,"continuation_roster_only":True,
        "new_listings_not_added":True,"observed_actions_quarantined":True,"no_missing_day_imputation":True,
        "full_snapshot_reopened":False,"real_vaults_opened":1,"independent_calendar_verified":False,
        "historical_publication_time_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"prospective_predictions":0,
        "model_fit_runs":0,"actual_predictions_issued":0,"approved_training_rows":0,
        "approved_total_return_rows":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","sources","capture","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    dirs=[x.calendar_supplement.absolute(),x.sources.absolute(),x.capture.absolute()]
    require(all(q.parent==root for q in dirs+[out])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents,*dirs))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:secret=seed.secret_from_key(key)
    finally:del key
    try:rpt=run(root,*dirs,secret)
    finally:del secret
    raw=e.t.json_bytes(rpt)
    require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    e.t.write_once(out,raw)
    print(json.dumps({**rpt,"groups":[{k:z for k,z in g.items() if k!="rows"} for g in rpt["groups"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
