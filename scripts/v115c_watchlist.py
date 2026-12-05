"""V115C: local watchlist and dated institutional factor history.

Watchlists are stored by the user's browser, not by this server.
No filesystem writes, external requests, scheduler or trading.
"""
import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from scripts import v115b_stock_detail as b

a=b.a
ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"watchlist.html"
CHIP_NAMES=("foreign_net20_over_volume20_lag1","trust_net20_over_volume20_lag1",
    "dealer_net20_over_volume20_lag1")

def load(root):
    s=b.load(root)
    a.require(all(all(name in row["factors"] for name in CHIP_NAMES)
        for group in s["groups"] for row in group["details"].values()),"CHIP_FACTOR_SCOPE")
    return {**s,"watchlist_storage":"BROWSER_LOCAL_ONLY","watchlist_server_writes":False,
        "chip_factor_history_scope":"LAG1_NORMALIZED_20_SESSION_FACTORS_NOT_DAILY_FLOW"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8767)
    p.add_argument("--check",action="store_true")
    z=p.parse_args();a.require(1024<=z.port<=65535,"PORT_SCOPE")
    snapshot=load(z.root.absolute())
    html=ASSET.read_bytes();a.require(0<len(html)<=256*1024,"UI_SCOPE")
    print(json.dumps({k:v for k,v in snapshot.items() if k!="groups"},ensure_ascii=False,indent=2),flush=True)
    if z.check:
        print("V115C_WATCHLIST_CHECK_COMPLETE",flush=True);return
    with ThreadingHTTPServer(("127.0.0.1",z.port),a.handler(snapshot,html,z.port)) as server:
        print(f"V115C http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
