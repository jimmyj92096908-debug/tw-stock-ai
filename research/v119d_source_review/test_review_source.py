import hashlib
from pathlib import Path
import tempfile
import unittest
from review_source import read_source, review, save

class ReviewTests(unittest.TestCase):
    def test_logic(self):
        text, result = review('def private_fn(rows):\n    return sum(rows)/len(rows)\n')
        self.assertIn('sum(rows) / len(rows)', text)
        self.assertNotIn('private_fn', text)
        self.assertEqual(result['function_map'][0]['start'], 1)
    def test_strings_and_identifiers(self):
        text, result = review('import private_module\nprivate_user = "secret-token"\nprivate_user.private_attr(private_arg=123456789)\n# private-comment\n')
        for value in ('private_module','private_user','secret-token','private_attr','private_arg','123456789','private-comment'):
            self.assertNotIn(value,text)
        self.assertEqual(result['masked_literal_count'], 2)
    def test_keys(self):
        text, _ = review('rows.append({"stock_id": stock_id, "selected_mean": 0.0025, "unknown_key": 20})')
        self.assertIn("'stock_id': stock_id",text)
        self.assertIn('0.0025',text)
        self.assertNotIn('unknown_key',text)
    def test_no_execute(self):
        text, _ = review('raise RuntimeError("never-run")')
        self.assertNotIn('never-run',text)
    def test_fstring_bytes(self):
        text, _ = review('x=f"private-prefix {private_name}"\ny=b"private-bytes"')
        self.assertNotIn('private-',text)
        self.assertNotIn('private_name',text)
    def test_pin_and_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.txt'; raw=b'x=1\n'; p.write_bytes(raw); pin=hashlib.sha256(raw).hexdigest()
            self.assertEqual(read_source(p,pin,1),raw.decode())
            with self.assertRaises(ValueError): read_source(p,pin,2)
            p.write_bytes(b'x=2\n')
            with self.assertRaises(ValueError): read_source(p,pin,1)
    def test_save(self):
        with tempfile.TemporaryDirectory() as d:
            name,digest=save(d,'masked\n'); p=Path(d)/name/'masked-static-review.txt'
            self.assertEqual(p.read_text(),'masked\n');self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest)
            self.assertNotEqual(save(d,'masked\n')[0],name)
    def test_repo_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'.git').mkdir()
            with self.assertRaises(ValueError): save(d,'masked')
    def test_deterministic(self):
        source='def x(a):\n    return a.private_fn(10)\n'
        self.assertEqual(review(source),review(source))
    def test_syntax(self):
        with self.assertRaises(SyntaxError): review('if :')

if __name__=='__main__': unittest.main()
