import json
import struct
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from scripts import v115f_installable_pwa as f

class PWA(unittest.TestCase):
    def test_manifest(self):
        m=f.manifest()
        self.assertEqual((m["id"],m["start_url"],m["scope"],m["display"]),("/","/","/","standalone"))
        self.assertEqual([x["sizes"] for x in m["icons"]],["192x192","512x512"])
        self.assertFalse(m["prefer_related_applications"])

    def test_png_dimensions(self):
        for n in (192,512):
            raw=f.icon(n)
            self.assertEqual(raw[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II",raw[16:24]),(n,n))
        with self.assertRaises(ValueError):f.icon(42)

    def test_assets_and_security(self):
        html,paths=f.assets()
        self.assertIn(b'rel="manifest"',html)
        self.assertIn(b"initDaily();",html)
        self.assertIn(b"initPwa();",html)
        self.assertEqual(set(paths),{"/manifest.webmanifest","/icon-192.png","/icon-512.png","/sw.js"})
        self.assertIn("worker-src 'self'",f.CSP)
        self.assertIn("manifest-src 'self'",f.CSP)
        self.assertNotIn("caches.",paths["/sw.js"][0].decode())

    def test_http_allowlist_and_fresh_api(self):
        html,paths=f.assets()
        with ThreadingHTTPServer(("127.0.0.1",0),f.a.BaseHTTPRequestHandler) as server:
            port=server.server_port
            server.RequestHandlerClass=f.handler(Path("unused"),{"trade_authorized":False},html,paths,port)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def req(method,path,headers=None):
                conn=HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.request(method,path,headers=headers or {})
                    r=conn.getresponse()
                    return r.status,r.read(),dict(r.getheaders())
                finally:conn.close()
            try:
                for path in ["/",*paths]:
                    status,raw,h=req("GET",path)
                    self.assertEqual(status,200)
                    self.assertEqual(h["Cache-Control"],"no-store")
                    self.assertIn("worker-src 'self'",h["Content-Security-Policy"])
                    self.assertEqual(req("GET",path,{"Host":"evil.invalid"})[0],403)
                    self.assertEqual(req("GET",path,{"Sec-Fetch-Site":"cross-site"})[0],403)
                self.assertEqual(req("GET","/../private.twsekey")[0],404)
                self.assertEqual(req("POST","/api/research")[0],405)
                with patch.object(f.e,"read_daily",side_effect=[{"status":"WAITING"},{"status":"READY"}]):
                    self.assertEqual(json.loads(req("GET","/api/research")[1])["daily"]["status"],"WAITING")
                    self.assertEqual(json.loads(req("GET","/api/research")[1])["daily"]["status"],"READY")
            finally:
                server.shutdown();thread.join(timeout=5)

if __name__=="__main__":unittest.main()
