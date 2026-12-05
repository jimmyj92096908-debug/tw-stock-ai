from email.message import Message
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from scripts import v115g_private_mobile as g

OWNER="owner@example.invalid"
HOST="test-device.tail123.ts.net"
PORT=g.DEFAULT_PORT

def headers(**changes):
    values={"Host":HOST,"X-Forwarded-Proto":"https","Tailscale-User-Login":OWNER,
        "Sec-Fetch-Site":"same-origin"}
    values.update(changes)
    h=Message()
    for k,v in values.items():
        if v is not None:h[k]=v
    return h

class PrivateMobile(unittest.TestCase):
    def test_config(self):
        self.assertEqual(g.config(OWNER,HOST,PORT),(OWNER,HOST,PORT))
        for owner,host,port in [(OWNER,"127.0.0.1",PORT),
                (OWNER,"evil.example",PORT),("",HOST,PORT),(OWNER,HOST,8767)]:
            with self.assertRaises(ValueError):g.config(owner,host,port)

    def test_valid_only_owner_and_https(self):
        self.assertTrue(g.authorized("127.0.0.1",headers(),OWNER,HOST,PORT))
        self.assertTrue(g.authorized("127.0.0.1",headers(**{"Sec-Fetch-Site":"none","Host":HOST+":443"}),OWNER,HOST,PORT))
        for change in [{"Tailscale-User-Login":None},{"Tailscale-User-Login":"other@example.invalid"},
            {"X-Forwarded-Proto":"http"},{"X-Forwarded-Proto":None},{"Host":"evil.invalid"},
            {"Origin":"https://evil.invalid"},{"Sec-Fetch-Site":"cross-site"}]:
            self.assertFalse(g.authorized("127.0.0.1",headers(**change),OWNER,HOST,PORT))
        self.assertFalse(g.authorized("100.64.0.1",headers(),OWNER,HOST,PORT))

    def test_duplicate_headers_fail_closed(self):
        for k,v in [("Tailscale-User-Login",OWNER),("Host",HOST),("X-Forwarded-Proto","https")]:
            h=headers();h[k]=v
            self.assertFalse(g.authorized("127.0.0.1",h,OWNER,HOST,PORT))

    def test_http_protects_every_asset_and_api(self):
        html,paths=g.f.assets()
        # Test server uses an ephemeral port, but the production config is fixed.
        with ThreadingHTTPServer(("127.0.0.1",0),g.a.BaseHTTPRequestHandler) as server:
            server.RequestHandlerClass=g.handler(Path("unused"),{"trade_authorized":False},html,paths,OWNER,HOST,PORT)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def req(method,path,auth=False):
                conn=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                try:
                    conn.request(method,path,headers=dict(headers().items()) if auth else {"Host":HOST})
                    r=conn.getresponse()
                    return r.status,r.read(),dict(r.getheaders())
                finally:conn.close()
            try:
                with patch.object(g.f.e,"read_daily",return_value={"status":"WAITING_SCHEDULE"}) as feed:
                    for path in ["/",*paths,"/api/research"]:
                        self.assertEqual(req("GET",path)[0],403)
                    feed.assert_not_called()
                    for path in ["/",*paths,"/api/research"]:
                        status,raw,h=req("GET",path,True)
                        self.assertEqual(status,200)
                        self.assertEqual(h["Cache-Control"],"no-store")
                    self.assertEqual(json.loads(req("GET","/api/research",True)[1])["daily"]["status"],"WAITING_SCHEDULE")
                    self.assertEqual(req("GET","/../private.twsekey",True)[0],404)
                    self.assertEqual(req("POST","/api/research",True)[0],405)
            finally:
                server.shutdown();thread.join(timeout=5)

if __name__=="__main__":unittest.main()
