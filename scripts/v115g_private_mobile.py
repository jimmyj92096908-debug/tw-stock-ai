"""V115G: owner-only private HTTPS proxy backend.

The transport and account authentication belong to Tailscale Serve. Never
expose this listener directly or use Funnel. A local process is trusted;
the identity headers are not cryptographically authenticated at this hop.
The existing V115F desktop service can remain on its own port.
"""
import argparse
from http.server import ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import re
from scripts import v115f_installable_pwa as f

a=f.a
DEFAULT_PORT=8768

def config(owner,host,port):
    a.require(type(owner) is str and 1<=len(owner)<=254 and owner.isascii()
        and re.fullmatch(r"[!-~]+",owner) and "@" in owner,"OWNER_SCOPE")
    a.require(type(host) is str and len(host)<=253 and
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.ts\.net",host),
        "HTTPS_HOST_SCOPE")
    a.require(type(port) is int and port==DEFAULT_PORT,"PRIVATE_PORT_SCOPE")
    return owner,host,port

def authorized(peer,headers,owner,host,port):
    if peer!="127.0.0.1":return False
    # Serve strips incoming identity headers and supplies the authenticated
    # user's login. Funnel requests do not receive this identity.
    logins=headers.get_all("Tailscale-User-Login",[])
    hosts=headers.get_all("Host",[])
    protos=headers.get_all("X-Forwarded-Proto",[])
    origins=headers.get_all("Origin",[])
    sites=headers.get_all("Sec-Fetch-Site",[])
    if len(logins)!=1 or not logins[0].isascii() or not hmac.compare_digest(logins[0],owner):
        return False
    if hosts not in ([host],[host+":443"]):return False
    if protos!=["https"]:return False
    if origins not in ([],["https://"+host]):return False
    if sites not in ([],["same-origin"],["none"]):return False
    return True

def handler(root,snapshot,html,paths,owner,host,port):
    owner,host,port=config(owner,host,port)
    parent=f.handler(root,snapshot,html,paths,port)
    class Handler(parent):
        def setup(self):
            super().setup()
            self.connection.settimeout(20)
        def do_GET(self):
            if not authorized(self.client_address[0],self.headers,owner,host,port):
                return self.response(403,b"Private access denied","text/plain; charset=utf-8")
            # Normalize only after validating the original proxy request.
            self.headers.replace_header("Host",f"127.0.0.1:{port}")
            return super().do_GET()
        def do_POST(self):
            return self.response(405,b"Read only","text/plain; charset=utf-8")
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--owner",required=True)
    p.add_argument("--host",required=True)
    p.add_argument("--check",action="store_true")
    z=p.parse_args()
    owner,host,port=config(z.owner,z.host,DEFAULT_PORT)
    root=z.root.absolute();snapshot=f.e.d.load(root);html,paths=f.assets()
    html=html.replace("此版本限本機服務。".encode(),"此版本經私人 HTTPS 網路提供服務。".encode()).replace(
        "手機遠端連線尚未啟用。".encode(),"僅限指定帳號與已登入私人網路的裝置。".encode()).replace(
        "私人本機預覽".encode(),"私人 HTTPS 研究".encode()).replace(b"V115F",b"V115G")
    print(json.dumps({"status":"V115G_PRIVATE_BACKEND_READY","historical_score_rows":snapshot["score_rows"],
        "bind_address":"127.0.0.1","port":port,"owner_required":True,"https_proxy_required":True,
        "public_access_authorized":False,"proxy_configured_by_app":False,"remote_access_verified":False,
        "trade_authorized":False,"model_release":"BLOCKED"},indent=2),flush=True)
    if z.check:return
    with ThreadingHTTPServer(("127.0.0.1",port),handler(root,snapshot,html,paths,owner,host,port)) as server:
        print("V115G private proxy backend listening on loopback only (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
