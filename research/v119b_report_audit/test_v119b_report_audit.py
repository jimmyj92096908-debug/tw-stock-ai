import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from v119b_report_audit import EXPECTED, ALIASES, audit, inventory, read_pinned


def fixture():
    return {**EXPECTED, 'fits': [{} for _ in range(32)],
            'summaries': [{} for _ in range(16)], 'window_records': []}


class AuditTests(unittest.TestCase):
    def test_scope(self):
        r = audit(fixture())
        self.assertEqual(r['model_release'], 'BLOCKED')
        self.assertEqual(r['cost_reprice_status'], 'BLOCKED')
        self.assertEqual(r['approved_training_rows'], 0)
        self.assertEqual(r['new_model_fit_runs'], 0)

    def test_all_scope_fields_fail_closed(self):
        for k in EXPECTED:
            report = fixture(); del report[k]
            with self.subTest(key=k), self.assertRaises(ValueError):
                audit(report)

    def test_bool_int_not_equivalent(self):
        for k, v in [('trade_authorized', 0), ('approved_training_rows', False)]:
            r = fixture(); r[k] = v
            with self.assertRaises(ValueError): audit(r)

    def test_count(self):
        for key in ('fits', 'summaries'):
            r = fixture(); r[key].pop()
            with self.assertRaises(ValueError): audit(r)

    def test_empty_inventory(self):
        self.assertEqual(inventory([])['all_aliases_same_row_count'], 0)

    def test_alias_presence_not_approval(self):
        r = fixture(); row = {sorted(a)[0]: 'unverified' for a in ALIASES.values()}
        r['window_records'] = [row]
        out = audit(r)
        self.assertEqual(out['sections']['window_records']['all_aliases_same_row_count'], 1)
        self.assertFalse(out['historical_execution_evidence_verified'])
        self.assertEqual(out['cost_reprice_status'], 'BLOCKED')

    def test_null_and_separated_fields(self):
        r = inventory([{'stock_id': '2330', 'quantity': None}, {'shares': 1000}])
        self.assertEqual(r['nonnull_alias_row_counts']['quantity'], 1)
        self.assertEqual(r['all_aliases_same_row_count'], 0)

    def test_redaction(self):
        r = fixture(); r['window_records'] = {'private_key_example': [{'stock_id': 'private_value_example'}]}
        out = json.dumps(audit(r))
        self.assertNotIn('private_key_example', out)
        self.assertNotIn('private_value_example', out)

    def test_pin(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'report.json'; raw = b'{"x":1}'; p.write_bytes(raw)
            pin = hashlib.sha256(raw).hexdigest()
            self.assertEqual(read_pinned(p, pin), {'x': 1})
            p.write_bytes(b'{"x":2}')
            with self.assertRaisesRegex(ValueError, 'PARENT_HASH_MISMATCH'): read_pinned(p, pin)

    def test_duplicate_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'report.json'
            for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'):
                p.write_bytes(raw)
                with self.assertRaises(ValueError): read_pinned(p, hashlib.sha256(raw).hexdigest())

    def test_read_only_repeat(self):
        r = fixture(); original = copy.deepcopy(r)
        self.assertEqual(audit(r), audit(r)); self.assertEqual(r, original)


if __name__ == '__main__': unittest.main(verbosity=2)
