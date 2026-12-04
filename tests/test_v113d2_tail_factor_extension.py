from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import hashlib
import tempfile
import unittest
import numpy as np
from scripts import v113d2_tail_factor_extension as e

CAL=["2026-11-19",*e.SIGNALS]
# Include the first institutional source date as well.
CAL=["2026-11-19","2026-11-20",*e.SIGNALS]

class TailExtension(unittest.TestCase):
    def test_lag_one_no_label_and_market_isolation(self):
        tech={(m,day):{"2330":[1.]*12,"2331":[2.]*12}
            for m in e.MARKETS for day in e.SIGNALS}
        chip={(m,day):{"2330":[i,0.,-i],"2332":[3.,4.,5.]}
            for m in e.MARKETS for i,day in enumerate(e.t.DATES)}
        chip["tpex",e.t.DATES[0]]["2330"]=[99.,0.,0.]
        out=e.assemble(CAL,tech,chip)
        self.assertEqual(len(out),10)
        for g in out:
            self.assertEqual(g["joined_feature_rows"],1)
            self.assertEqual(g["rows"][0]["stock_id"],"2330")
            self.assertEqual(g["rows"][0]["features"][:12],[1.]*12)
            self.assertEqual(g["feature_sha256"],e.d.a.digest(g["rows"]))
            self.assertEqual(g["chip_source_date"],e.t.DATES[e.SIGNALS.index(g["date"])])
            self.assertNotIn("label",g["rows"][0])
        self.assertEqual(out[0]["rows"][0]["features"][-3:],[0.,0.,0.])
        self.assertEqual(out[1]["rows"][0]["features"][-3:],[99.,0.,0.])
        self.assertEqual(out[-2]["rows"][0]["features"][-3:],[4.,0.,-4.])

    def test_missing_chips_never_imputed(self):
        g=e.assemble(CAL,{("twse",e.SIGNALS[0]):{"2330":[1.]*12}}, {})
        self.assertEqual(g[0]["technical_rows"],1)
        self.assertEqual(g[0]["joined_feature_rows"],0)
        self.assertEqual(g[0]["rows"],[])

    def test_invalid_scope_vectors_and_exclusions(self):
        with self.assertRaises(ValueError):e.assemble(CAL[:-1],{}, {})
        with self.assertRaises(ValueError):e.assemble(CAL,{("twse","2026-11-20"):{}},{})
        for sid,x in (("1589",[1.]*12),("1808",[1.]*12),("2330",[1.]*11),("2330",[float("nan")]*12)):
            with self.assertRaises(ValueError):
                e.assemble(CAL,{("twse",e.SIGNALS[0]):{sid:x}},
                    {("twse",e.t.DATES[0]):{sid:[0.,0.,0.]}})

    def test_normalization_requires_complete_positive_20_sessions(self):
        bars=np.ones((25,3),dtype=int);bars[:,2]=10
        c=SimpleNamespace(bars={("twse","2330"):bars},index={"end":19})
        self.assertEqual(e.window_vector(c,"twse","2330","end",(20,-40,0)),(.1,-.2,0.))
        self.assertIsNone(e.window_vector(c,"tpex","2330","end",(20,-40,0)))
        bars[0,2]=0
        self.assertIsNone(e.window_vector(c,"twse","2330","end",(20,-40,0)))

    def test_capture_receipts_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"v113d1-tail-institutional-fixture";folder.mkdir()
            template=({"response":"json"},"iso")
            entries=[]
            for (m,day),count in zip(e.t.PLAN,e.COUNTS,strict=True):
                raw=b'{"synthetic":true}'
                receipt={"market":m,"date":day,"source":e.t.r.URLS[m],
                    "params":e.t.r.parameters(m,day,template),"research_only":True,
                    "response_sha256":hashlib.sha256(raw).hexdigest(),
                    "captured_at_utc":"2026-12-04T21:12:00+00:00"}
                stem=f"{m}-{day}"
                (folder/(stem+".response.json")).write_bytes(raw)
                (folder/(stem+".receipt.json")).write_bytes(e.t.json_bytes(receipt))
                entries.append({**receipt,"status":"arithmetic_match","counts":{"ARITHMETIC_MATCH":count}})
            report={"status":"V113D1_TAIL_CAPTURE_COMPLETE","parent_sha256":e.t.PARENT_SHA,
                "verified_market_days":10,"http_request_attempts":10,"planned_requests":10,
                "automatic_retries":0,"arithmetic_rows_by_market":{"twse":5445,"tpex":3966},
                "original_cache_not_written":True,"historical_publication_time_verified":False,
                "incremental_factors_recomputed":False,"model_release":"BLOCKED",
                "trade_authorized":False,"actual_predictions_issued":0,"entries":entries}
            counts=dict(zip(e.t.PLAN,e.COUNTS))
            with patch.object(e.v.c.b.a,"pinned",return_value=report),patch.object(e.t.r,"tpex_template",return_value=template),patch.object(e.t.r,"inspect",side_effect=lambda raw,m,d:{"ARITHMETIC_MATCH":counts[m,d]}):
                out=e.load_capture(root,folder)
                self.assertEqual(set(out["twse"]),set(e.t.DATES))
                self.assertEqual(out["tpex"][e.t.DATES[0]],{"synthetic":True})
                (folder/"twse-2026-11-20.response.json").write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError,"CAPTURE_BINDING"):e.load_capture(root,folder)

if __name__=="__main__":unittest.main()
