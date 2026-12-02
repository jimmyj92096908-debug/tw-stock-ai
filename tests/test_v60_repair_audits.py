import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from datetime import datetime
from decimal import Decimal
import numpy as np
from scripts import v51_tdcc_probe as td
from scripts import v60_tdcc_adjustment_audit as t
from scripts import v60_validation_label_audit as a

class RepairAudits(unittest.TestCase):
    def tiers(self,adj,total):
        r={i:(0,0,Decimal(0)) for i in range(1,16)}
        r[15]=(1,2000000,Decimal(200000000)/total)
        r[16]=(None,adj,None)
        r[17]=(1,total,Decimal(100))
        return r

    def test_signed_adjustments(self):
        for adj,total,expected in ((100,2000100,"ADD_SIGNED_ADJUSTMENT"),
                                    (-100,2000100,"SUBTRACT_SIGNED_ADJUSTMENT"),
                                    (200,2000100,"UNRECONCILED")):
            row=t.arithmetic("2330","twse",self.tiers(adj,total))
            self.assertEqual(row["share_relation"],expected)
            self.assertTrue(row["holder_totals_match_without_adjustment"])

    def test_callback_preserves_quarantine(self):
        rows=self.tiers(100,2000100)
        raw=",".join(td.FIELDS)+"\n"+"".join(f"20261127,2330,{i},{'' if n is None else n},{s},{'' if p is None else p.quantize(Decimal('.01'))}\n" for i,(n,s,p) in rows.items())
        seen=[]
        r=td.parse(raw.encode(),{"2330":"twse"},datetime.fromisoformat(t.STAMP),on_adjustment=lambda s,m,v:seen.append(t.arithmetic(s,m,v)))
        self.assertEqual(r["matched_verified_rows"],0)
        self.assertEqual(r["blocked_counts"],{"TDCC_NONZERO_ADJUSTMENT_REVIEW":1})
        self.assertEqual(seen[0]["share_relation"],"ADD_SIGNED_ADJUSTMENT")

    def test_source_pin(self):
        with self.assertRaisesRegex(ValueError,"TDCC_REPLAY_SOURCE_PIN"):
            t.replay(b"wrong",t.RECEIPT,{},{})

    def test_missing_path(self):
        b=np.ones((6,3),dtype=int);b[1]=0;b[4,2]=0
        r=a.path_defects(b,0,5,list("abcdef"))
        self.assertEqual([x["reason"] for x in r],["ABSENT_OR_ALL_ZERO","NONPOSITIVE_STORED_COMPONENT"])
        self.assertTrue(r[0]["entry_session"])
        self.assertFalse(r[1]["exit_session"])

    def test_path_fail_closed(self):
        b=np.ones((6,3),dtype=int)
        with self.assertRaisesRegex(ValueError,"GAP_LABEL_WITHOUT_PATH_DEFECT"):
            a.path_defects(b,0,5,list("abcdef"))
        with self.assertRaisesRegex(ValueError,"GAP_PATH_SHAPE"):
            a.path_defects(b,1,5,list("abcdef"))

    def test_new_output_path_and_exclusive_write(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            folder=root/"v51-tdcc-probe-first"
            folder.mkdir()
            for name in ("source.csv","receipt.json","report.json"):
                (folder/name).write_bytes(b"fixture")
            out=root/"new.json"
            self.assertEqual(t.validate_paths(root,out),folder)
            self.assertFalse(out.exists())
            t.write_json(out,{"ok":True})
            before=out.read_bytes()
            with self.assertRaisesRegex(ValueError,"TDCC_REPLAY_PATH"):
                t.validate_paths(root,out)
            with self.assertRaises(FileExistsError):
                t.write_json(out,{"ok":False})
            self.assertEqual(out.read_bytes(),before)
            with self.assertRaisesRegex(ValueError,"TDCC_REPLAY_PATH"):
                t.validate_paths(root,folder/"wrong.json")

    def test_output_link_and_permission_fail_closed(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            folder=root/"v51-tdcc-probe-first"
            folder.mkdir()
            for name in ("source.csv","receipt.json","report.json"):
                (folder/name).write_bytes(b"fixture")
            out=root/"new.json"
            original=Path.lstat
            def fake(path,*args,**kwargs):
                if path==out:
                    # Simulate any existing leaf, including a dangling link or junction,
                    # without requiring Windows developer mode or symlink privileges.
                    return original(folder/"source.csv",*args,**kwargs)
                return original(path,*args,**kwargs)
            with patch.object(Path,"lstat",fake):
                with self.assertRaisesRegex(ValueError,"TDCC_REPLAY_PATH"):
                    t.validate_paths(root,out)
            def denied(path,*args,**kwargs):
                if path==out:
                    raise PermissionError("denied")
                return original(path,*args,**kwargs)
            with patch.object(Path,"lstat",denied):
                with self.assertRaises(PermissionError):
                    t.validate_paths(root,out)
            (folder/"source.csv").unlink()
            with self.assertRaises(FileNotFoundError):
                t.validate_paths(root,out)
