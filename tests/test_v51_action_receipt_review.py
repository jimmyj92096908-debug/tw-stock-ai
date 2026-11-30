import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_action_receipt_review import audit,tables

def save(folder,name,payload,source="https://www.twse.com.tw/rwd/zh/exRight/TWT49U",wrong=False):
    raw=json.dumps(payload,ensure_ascii=False).encode()
    (folder/(name+".json")).write_bytes(raw)
    (folder/(name+".receipt.json")).write_text(json.dumps({"response_sha256":"0"*64 if wrong else hashlib.sha256(raw).hexdigest(),"source":source,"kind":"ex"}))

def payload(cash="1.5"):
    return {"stat":"OK","fields":["股票代號","除權息日期","權/息","現金股利"],
            "data":[["2330","114/01/03","息",cash],["1589","114/01/03","息","1"]]}

class ReceiptReview(unittest.TestCase):
    def test_hash_and_source_required(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-action-cache"
            f.mkdir()
            save(f,"a",payload())
            save(f,"b",payload("2"),wrong=True)
            save(f,"c",payload("3"),source="unknown")
            r=audit(root)
            self.assertEqual(r["candidate_typed_identities"],1)
            self.assertEqual(r["folders"][f.name]["hash_matched_raw_payloads"],2)
            self.assertEqual(r["folders"][f.name]["source_unrecognized_or_conflicting"],1)
            self.assertEqual(r["approved_total_return_rows"],0)
    def test_amount_disagreement_and_table_width(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-action-cache"
            f.mkdir()
            save(f,"a",payload())
            save(f,"b",payload("2"))
            r=audit(root)
            self.assertEqual(r["candidate_typed_identities"],1)
            self.assertEqual(r["candidate_amount_field_disagreements"],1)
        bad=payload()
        bad["data"][0].pop()
        with self.assertRaises(ValueError):
            tables(bad,"ex")
    def test_nested_tpex_table(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-tpex-action-cache"
            f.mkdir()
            save(f,"a",{"stat":"OK","tables":[{"fields":["other"],"data":[["x"]]},payload()]},
                 source="https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ")
            r=audit(root)
            self.assertEqual(r["candidate_types"][0]["market"],"tpex")
            self.assertFalse(r["corporate_action_coverage_verified"])
