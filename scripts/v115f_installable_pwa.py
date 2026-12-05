"""V115F: installable private loopback PWA. Never cache research responses."""
import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import struct
import zlib
from scripts import v115e_daily_research_feed as e

a=e.a
ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"pwa.html"
WORKER=ASSET.with_name("sw.js")
CSP="default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"

def icon(size):
    a.require(size in (192,512),"ICON_SIZE")
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    rows=bytearray()
    # Geometric candlestick mark on a dark, opaque background.
    for j in range(size):
        rows.append(0)
        y=j*100//size
        for i in range(size):
            x=i*100//size
            col=(12,21,35)
            for cx,hi,lo,top,bottom in ((30,38,76,48,65),(50,25,67,35,53),(70,18,57,25,43)):
                if abs(x-cx)<=1 and hi<=y<=lo or abs(x-cx)<=5 and top<=y<=bottom:
                    col=(112,217,204)
            rows.extend(col)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",size,size,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(rows,9))+chunk(b"IEND",b"")

def manifest():
    return {"id":"/","name":"台股 AI 研究","short_name":"台股 AI","lang":"zh-Hant",
        "start_url":"/","scope":"/","display":"standalone","background_color":"#0c1523",
        "theme_color":"#0c1523","prefer_related_applications":False,
        "icons":[{"src":f"/icon-{n}.png","sizes":f"{n}x{n}","type":"image/png","purpose":"any"} for n in (192,512)]}

def assets():
    html=ASSET.read_bytes();worker=WORKER.read_bytes()
    a.require(0<len(html)<=256*1024 and 0<len(worker)<=8192,"PWA_ASSET_SCOPE")
    paths={"/manifest.webmanifest":(json.dumps(manifest(),ensure_ascii=False).encode("utf-8"),"application/manifest+json; charset=utf-8"),
        "/sw.js":(worker,"application/javascript; charset=utf-8")}
    for n in (192,512):paths[f"/icon-{n}.png"]=(icon(n),"image/png")
    return html,paths

def handler(root,snapshot,html,paths,port):
    parent=e.handler(root,snapshot,html,port)
    allowed={f"127.0.0.1:{port}",f"localhost:{port}"}
    class Handler(parent):
        def response(self,status,body,kind):
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",CSP)
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            if self.headers.get("Host") not in allowed or self.headers.get("Sec-Fetch-Site")=="cross-site":
                return self.response(403,b"Forbidden","text/plain")
            if self.path in paths:
                raw,kind=paths[self.path]
                return self.response(200,raw,kind)
            return super().do_GET()
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8767)
    p.add_argument("--check",action="store_true")
    z=p.parse_args();a.require(1024<=z.port<=65535,"PORT_SCOPE")
    root=z.root.absolute();snapshot=e.d.load(root);html,paths=assets()
    feed=e.read_daily(root)
    print(json.dumps({"status":"V115F_PWA_READY","historical_score_rows":snapshot["score_rows"],
        "daily_status":feed["status"],"manifest_icons":[192,512],"display":"standalone",
        "bind_address":"127.0.0.1","research_response_cache":False,"offline_research":False,
        "mobile_remote_access":False,"watchlist_storage":snapshot["watchlist_storage"],
        "trade_authorized":False,"model_release":"BLOCKED"},ensure_ascii=False,indent=2),flush=True)
    if z.check:return
    with ThreadingHTTPServer(("127.0.0.1",z.port),handler(root,snapshot,html,paths,z.port)) as server:
        print(f"V115F http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
