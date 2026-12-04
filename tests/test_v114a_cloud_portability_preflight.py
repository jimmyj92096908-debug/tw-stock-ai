from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from scripts import v114a_cloud_portability_preflight as a

def models():
    return {h:{"mean":[0.]*15,"scale":[1.]*15,
        "coefficients":[.1 if i==0 else 0. for i in range(15)],
        "intercept":h/1000} for h in (5,20)}

class Preflight(unittest.TestCase):
    def test_inventory_only_counts_no_filenames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"private-synthetic.v51enc").write_bytes(b"abc")
            (root/"sub").mkdir()
            (root/"sub"/"report.json").write_bytes(b"{}")
            q=a.inventory(root)
            self.assertEqual(q["regular_files"],2)
            self.assertEqual(q["directories"],2)
            self.assertEqual(q["logical_bytes"],5)
            self.assertEqual(q["encrypted_archive_bytes"],3)
            self.assertEqual(q["file_contents_read_for_inventory"],0)
            self.assertEqual(q["filenames_exported"],0)
            self.assertTrue(q["inventory_complete_for_regular_files"])
            self.assertNotIn("private-synthetic",str(q))

    def test_repository_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/".git").mkdir()
            with self.assertRaisesRegex(ValueError,"PRIVATE_SCOPE"):
                a.inventory(root)

    def test_nested_git_checkout_and_worktree_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"data.v51enc").write_bytes(b"12345")
            checkout=root/"checkout";checkout.mkdir()
            (checkout/".git").mkdir()
            (checkout/"excluded.v51enc").write_bytes(b"123456789")
            worktree=root/"worktree";worktree.mkdir()
            (worktree/".git").write_text("gitdir: deliberately-not-read")
            (worktree/"private.txt").write_bytes(b"123456789")
            q=a.inventory(root)
            self.assertEqual(q["nested_repository_subtrees_excluded"],2)
            self.assertEqual(q["regular_files"],1)
            self.assertEqual(q["directories"],1)
            self.assertEqual(q["logical_bytes"],5)
            self.assertEqual(q["encrypted_archive_bytes"],5)
            self.assertTrue(q["inventory_complete_for_included_regular_files"])
            self.assertFalse(q["inventory_complete_for_regular_files"])
            self.assertTrue(q["excluded_repository_data_require_separate_review"])
            self.assertFalse(q["excluded_repository_bytes_measured"])
            self.assertNotIn("excluded.v51enc",str(q))
            cap=a.capacity(q)
            self.assertTrue(cap["included_scope_within_disk_scenario"])
            self.assertFalse(cap["within_disk_scenario"])
            self.assertTrue(cap["projection_excludes_unmeasured_repository_subtrees"])

    def test_worktree_as_root_still_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/".git").write_text("gitdir: not-read")
            with self.assertRaisesRegex(ValueError,"PRIVATE_SCOPE"):
                a.inventory(root)

    def test_budget_boundary_and_incomplete_inventory(self):
        limit=(a.DISK_BUDGET-a.SYSTEM_RESERVE)//2
        for n,complete,expected in ((limit,True,True),(limit+1,True,False),
            (0,False,False)):
            q=a.capacity({"logical_bytes":n,"inventory_complete_for_regular_files":complete,
                "inventory_complete_for_included_regular_files":complete,"nested_repository_subtrees_excluded":0})
            self.assertEqual(q["within_disk_scenario"],expected)
            self.assertEqual(q["included_scope_within_disk_scenario"],expected)
            self.assertEqual(q["projected_logical_bytes"],a.SYSTEM_RESERVE+2*n)
            self.assertFalse(q["provider_quota_verified"])

    def test_numeric_rank_parity(self):
        q=a.inference_probe(models())
        self.assertEqual(q,a.inference_probe(models()))
        self.assertTrue(a.compare_probe(q,q)["numeric_and_rank_parity"])
        changed={h:list(z) for h,z in q.items()}
        changed["5"][0]+=1
        self.assertFalse(a.compare_probe(changed,q)["numeric_and_rank_parity"])
        with self.assertRaises(ValueError):a.compare_probe({"5":[0.]*64},q)
        changed["5"][0]=np.nan
        with self.assertRaises(ValueError):a.compare_probe(changed,q)

    def test_synthetic_crypto(self):
        self.assertTrue(a.crypto_probe())

    def test_local_build_not_cloud_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);artifact=root/"synthetic.json";artifact.write_text("{}")
            with patch.object(a.v,"load",return_value=({},models())):
                r=a.build(root,artifact)
            self.assertEqual(r["status"],"V114A_LOCAL_PREFLIGHT_COMPLETE")
            self.assertTrue(r["synthetic_multisymbol_replay_pass"])
            self.assertTrue(r["synthetic_crypto_roundtrip_pass"])
            for k in ("cloud_deployed","computer_off_acceptance_pass",
                "linux_arm_cross_host_parity_verified","unattended_real_key_custody_verified",
                "full_session_live_feed_verified","trade_authorized"):self.assertFalse(r[k])
            for k in ("model_fit_runs","real_vaults_opened","actual_predictions_issued",
                "http_requests","production_neon_writes","line_messages_sent","orders_submitted"):
                self.assertEqual(r[k],0)
            self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":unittest.main()
