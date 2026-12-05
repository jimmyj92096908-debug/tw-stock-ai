import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
from scripts import v114e_runtime_diagnostics as e

def require(condition,code):
    if not condition:raise ValueError(code)

class Diagnostics(unittest.TestCase):
    def test_import_failure_is_review_not_success(self):
        with patch.object(e,"bindings",side_effect=ImportError("private detail")):
            r=e.diagnose(Path("unused"))
        self.assertEqual(r["stage"],"IMPORT")
        self.assertEqual(r["status"],"V114E_RUNTIME_REVIEW_REQUIRED")
        self.assertFalse(r["credentials_opened"])
        self.assertFalse(r["scheduler_enabled"])
        self.assertNotIn("private detail",str(r))

    def test_line_endings_reported_but_not_changed(self):
        with TemporaryDirectory() as t:
            mods=[];pins={}
            for i in range(5):
                p=Path(t)/f"mod{i}.py"
                p.write_bytes(b"x=1\n")
                mods.append(NS(__file__=str(p)))
                pins[p.name]=hashlib.sha256(b"x=1\r\n" if i==0 else b"x=1\n").hexdigest()
            mods[2].cross_rank=NS(__module__="_v114e_fixture")
            v=NS(b=mods[0],a=mods[1],c=mods[2],d=mods[3],require=require)
            with patch.dict(sys.modules,{"_v114e_fixture":mods[4]}):
                rows=e.source_checks(v,{"selected_source_sha256":pins})
            self.assertFalse(rows[0]["exact_match"])
            self.assertTrue(rows[0]["crlf_conversion_would_match"])
            self.assertTrue(all(r["exact_match"] for r in rows[1:]))
            self.assertEqual(Path(mods[0].__file__).read_bytes(),b"x=1\n")

    def fixture(self,root,*,version_match=True):
        manifest={"files":[{"fixture":1}],"historical_feature_rows":7123,"historical_score_rows":14246}
        artifact={"python_version":sys.version.split()[0] if version_match else "0.0.0",
            "numpy_version":"fixture"}
        path=root/"manifest.json";path.write_bytes(b"fixture")
        v=NS(require=require,c=NS(b=NS(a=NS(pinned=Mock(return_value=artifact)))),
            ARTIFACT_SHA="pin",b=NS(MAX_ARTIFACT=1024),np=NS(__version__="fixture"),
            verify_artifact=Mock())
        a=NS(v=v,m=NS(safe_file=lambda p,r:p),inventory=Mock(return_value=manifest["files"]),
            o=NS(NAMES={"artifact":"model.json"}),verify=Mock())
        b=NS(a=a,MANIFEST_NAME=path.name,MAX_MANIFEST=1024,MANIFEST_SHA="pin",
            parse_manifest=Mock(return_value=manifest),f=NS(file_sha=Mock(return_value="pin")))
        return b

    def test_runtime_mismatch_blocks_replay(self):
        with TemporaryDirectory() as t:
            root=Path(t);b=self.fixture(root,version_match=False)
            with patch.object(e,"bindings",return_value=b),patch.object(e,"source_checks",return_value=[{"exact_match":True}]):
                r=e.diagnose(root)
            self.assertEqual(r["stage"],"RUNTIME_VERSION")
            self.assertEqual(r["error_code"],"RESEARCH_RUNTIME_VERSION")
            b.a.verify.assert_not_called()

    def test_source_mismatch_blocks_replay(self):
        with TemporaryDirectory() as t:
            root=Path(t);b=self.fixture(root)
            with patch.object(e,"bindings",return_value=b),patch.object(e,"source_checks",return_value=[{"exact_match":False}]):
                r=e.diagnose(root)
            self.assertEqual(r["stage"],"SOURCE_BYTES")
            self.assertEqual(r["error_code"],"RESEARCH_SOURCE_PIN")
            b.a.verify.assert_not_called()

    def test_exact_replay_required_even_when_runtime_matches(self):
        with TemporaryDirectory() as t:
            root=Path(t);b=self.fixture(root)
            with patch.object(e,"bindings",return_value=b),patch.object(e,"source_checks",return_value=[{"exact_match":True}]):
                b.a.verify.side_effect=ValueError("SYNTHETIC_REPLAY_DRIFT")
                r=e.diagnose(root)
                self.assertEqual(r["stage"],"FULL_REPLAY")
                self.assertFalse(r["historical_inference_exact_replay"])
                b.a.verify.side_effect=None
                r=e.diagnose(root)
            self.assertEqual(r["status"],"V114E_RUNTIME_EXACT_REPLAY_COMPLETE")
            self.assertTrue(r["historical_inference_exact_replay"])
            self.assertFalse(r["trade_authorized"])
            self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":unittest.main()
