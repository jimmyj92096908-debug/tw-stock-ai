import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts import v114a_portable_inputs as p

class Portable(unittest.TestCase):
    def test_explicit_allowlist(self):
        names=p.names()
        self.assertEqual(len(names),108)
        self.assertEqual(len(set(names)),108)
        self.assertEqual(sum(n.endswith(".receipt.json") for n in names),45)
        self.assertEqual(sum(n.endswith(".response.json") for n in names),45)
        self.assertEqual(sum(n.endswith(".v51seed") for n in names),2)
        self.assertTrue(all(not n.startswith("/") and ".." not in Path(n).parts for n in names))
        self.assertFalse(any(".dpapi" in n or ".twsekey" in n or ".twseenc" in n or ".git" in n for n in names))
        self.assertNotIn(p.STANDBY_NAME,names)

    def test_inventory_excludes_unlisted_files(self):
        with TemporaryDirectory() as t,patch.object(p,"names",return_value=["a.json","sub/b.json"]):
            q=Path(t);(q/"sub").mkdir()
            (q/"a.json").write_bytes(b"hello");(q/"sub/b.json").write_bytes(b"world")
            (q/"secret.twsekey").write_bytes(b"test-only")
            first=p.inventory(q)
            self.assertEqual([r["relative_path"] for r in first],["a.json","sub/b.json"])
            self.assertEqual(sum(r["bytes"] for r in first),10)
            (q/"a.json").write_bytes(b"HELLO")
            self.assertNotEqual(first,p.inventory(q))

    def test_missing_file_rejected(self):
        with TemporaryDirectory() as t,patch.object(p,"names",return_value=["missing.json"]):
            with self.assertRaisesRegex(ValueError,"FILE_SCOPE"):p.inventory(Path(t))

    def test_manifest_no_added_files_or_paths(self):
        expected={"kind":p.KIND,"files":[{"relative_path":"a.json","bytes":1,"sha256":"a"*64}]}
        with patch.object(p,"verified_manifest",return_value=expected):
            self.assertEqual(p.verify(Path("fixture"),expected),expected)
            for wrong in ({**expected,"files":[]},{**expected,"extra":1},
                {**expected,"files":[{"relative_path":"../secret","bytes":1,"sha256":"a"*64}]}):
                with self.assertRaisesRegex(ValueError,"PORTABLE_MANIFEST_DRIFT"):p.verify(Path("fixture"),wrong)

    def test_replay_refused_on_input_drift(self):
        base={"historical_inference_exact_replay":True,"historical_feature_rows":7123,"historical_score_rows":14246}
        with patch.object(p,"inventory",side_effect=[[{"x":1}],[{"x":2}]]),patch.object(p.b,"preflight",return_value=(None,base,None,None,None,None,{})),patch.object(p.m,"parent"):
            with self.assertRaisesRegex(ValueError,"INPUTS_CHANGED_DURING_REPLAY"):p.verified_manifest(Path("fixture"))

if __name__=="__main__":unittest.main()
