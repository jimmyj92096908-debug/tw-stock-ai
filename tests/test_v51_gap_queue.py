import unittest
from scripts.v51_gap_queue import plan,digest,validate
from scripts.v51_gap_monthly_pilot import classify
from tests.test_v51_monthly_gap_review import payload
import json

class GapQueue(unittest.TestCase):
    def test_priority_and_limit(self):
        keys=[["twse","2330","2025-01-03"],["twse","2330","2025-01-06"],["twse","2317","2025-01-03"],["tpex","3105","2025-01-03"]]
        self.assertEqual(plan(keys,1),[("2330","2025-01",["2025-01-03","2025-01-06"])])
        with self.assertRaises(ValueError):
            plan(keys,13)
        with self.assertRaises(ValueError):
            validate({"keys":keys,"keys_sha256":digest(keys)})
    def test_month_classification(self):
        raw=json.dumps(payload(),ensure_ascii=False).encode()
        self.assertEqual(classify(raw,"2330","2025-01",["2025-01-03","2025-01-06","2025-01-07"]),
                         {"2025-01-03":"valid_candidate","2025-01-06":"invalid_ohlcv","2025-01-07":"no_row"})
        with self.assertRaises(ValueError):
            classify(raw,"2317","2025-01",["2025-01-03"])
        self.assertEqual(classify(b'{"stat":"no data"}',"2330","2025-01",["2025-01-03"]),{"2025-01-03":"unverified_no_data_or_error"})
