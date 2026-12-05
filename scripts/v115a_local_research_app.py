"""Owner-local, read-only research dashboard. No trade or external services."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import stat

REPORT="v113d6-week-inference-20261205-112319-830.json"
PIN="28edbd4762a2089ca55e4a8ab980a9146c31534b80bb2b1b5d6af2bff0f3252e"
ARTIFACT="58b67cf90c9550e1547bb3db5cd34dda900af90704e34fdc15334a536eaa8f8b"
DATES=("2026-11-30","2026-12-01","2026-12-02","2026-12-03","2026-12-04")
COUNTS=(901,531,901,528,900,525,898,525,894,520)
ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"index.html"
LIMIT=16*1024*1024

def require(ok,code):
    if not ok:raise ValueError(code)

def safe_path(path):
    for q in (path,*path.parents):
        st=q.lstat()
        require(not stat.S_ISLNK(st.st_mode) and not getattr(st,"st_file_attributes",0)&0x400,"UNSAFE_PATH")
        if q!=path:require(q.is_dir() and not (q/".git").exists(),"PRIVATE_SCOPE")
    require(path.is_file() and 0<path.stat().st_size<=LIMIT,"REPORT_SCOPE")
    return path

def project(r):
    require(r["status"]=="V113D6_POST_CUTOFF_HISTORICAL_INFERENCE_COMPLETE"
        and r["frozen_artifact_sha256"]==ARTIFACT
        and r["training_cutoff"]=="2026-11-27" and r["latest_historical_signal_date"]==DATES[-1]
        and r["scored_feature_rows"]==7123 and r["score_rows"]==14246 and r["latest_cohort_rows"]==1414
        and r["historical_replay_only"] is True and r["trade_authorized"] is False
        and r["prospective_protocol_activated"] is False
        and r["independent_out_of_sample_performance_verified"] is False
        and r["eligible_roster_verified"] is False and r["model_release"]=="BLOCKED","REPORT_SCOPE")
    require(len(r["cohorts"])==10,"COHORT_COUNT")
    groups=[]
    for i,g in enumerate(r["cohorts"]):
        market=("twse","tpex")[i%2];day=DATES[i//2];n=COUNTS[i]
        require(g["market"]==market and g["date"]==day and g["cohort_rows"]==n
            and g["historical_replay_only"] is True and set(g["scores"])=={"5","20"},"COHORT_SCOPE")
        score_groups={};prior_ids=None
        for h in ("5","20"):
            rows=g["scores"][h]
            require(len(rows)==n,"ROW_COUNT")
            ids=set();last=None;prev_id=None;out=[]
            for rank,z in enumerate(rows,1):
                sid=z["stock_id"];score=z["score"]
                require(isinstance(sid,str) and len(sid)==4 and sid.isascii() and sid.isdigit()
                    and sid not in ("1589","1808") and sid not in ids,"STOCK_SCOPE")
                require(type(score) in (int,float) and math.isfinite(score)
                    and z["rank"]==rank and z["research_top20"] is (rank<=math.ceil(n*.2))
                    and (last is None or score<last or score==last and sid>prev_id),"RANK_SCOPE")
                ids.add(sid);last=score;prev_id=sid
                out.append({"stock_id":sid,"score":score,"rank":rank,"research_top20":z["research_top20"]})
            require(prior_ids is None or ids==prior_ids,"HORIZON_ROSTER")
            prior_ids=ids;score_groups[h]=out
        groups.append({"date":day,"market":market,"cohort_rows":n,"scores":score_groups})
    return {"schema":"V115A_RESEARCH_SNAPSHOT","source_date":DATES[-1],
        "training_cutoff":"2026-11-27","dates":list(DATES),"feature_rows":7123,"score_rows":14246,
        "latest_cohort_rows":1414,"groups":groups,"historical_replay_only":True,
        "profitability_verified":False,"eligible_roster_verified":False,
        "live_data":False,"trade_authorized":False,"model_release":"BLOCKED"}

def load(root):
    p=safe_path(root/REPORT)
    with p.open("rb") as f:raw=f.read(LIMIT+1)
    require(len(raw)<=LIMIT and hashlib.sha256(raw).hexdigest()==PIN,"REPORT_PIN")
    return project(json.loads(raw.decode("utf-8-sig")))

def handler(snapshot,html,port):
    data=json.dumps(snapshot,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
    allowed={f"127.0.0.1:{port}",f"localhost:{port}"}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def response(self,status,body,kind):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            if self.headers.get("Host") not in allowed or self.headers.get("Sec-Fetch-Site")=="cross-site":
                return self.response(403,b"Forbidden","text/plain")
            if self.path=="/":return self.response(200,html,"text/html; charset=utf-8")
            if self.path=="/api/research":return self.response(200,data,"application/json; charset=utf-8")
            return self.response(404,b"Not found","text/plain")
        def do_POST(self):self.response(405,b"Read only","text/plain")
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--check",action="store_true")
    z=p.parse_args()
    require(1024<=z.port<=65535,"PORT_SCOPE")
    snapshot=load(z.root.absolute())
    html=ASSET.read_bytes()
    require(0<len(html)<=256*1024,"UI_SCOPE")
    print(json.dumps({k:v for k,v in snapshot.items() if k!="groups"},ensure_ascii=False,indent=2),flush=True)
    if z.check:
        print("V115A_SNAPSHOT_CHECK_COMPLETE",flush=True)
        return
    with ThreadingHTTPServer(("127.0.0.1",z.port),handler(snapshot,html,z.port)) as server:
        print(f"V115A http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
