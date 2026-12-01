import unittest
from scripts.v51_mops_overlay_ridge import patch_label,load_overlay,BINDING_PIN,FEATURE_SHA
class OverlayRidge(unittest.TestCase):
    def test_exact_outcome_patch(self):
        self.assertEqual(patch_label(-.04,(-.04,.003)),.003)
    def test_raw_drift(self):
        with self.assertRaises(ValueError):
            patch_label(-.05,(-.04,.003))
    def test_no_missing_or_negative_increment(self):
        for raw,pair in ((float("nan"),(0,1)),(0,(0,-.1)),(0,(0,float("inf")))):
            with self.assertRaises(ValueError):
                patch_label(raw,pair)
    def test_bad_provenance(self):
        with self.assertRaisesRegex(ValueError,"OVERLAY_PROVENANCE"):
            load_overlay({"prior_binding_rows_sha256":"wrong","feature_sha256":FEATURE_SHA},[])
    def test_partial_overlay_rejected(self):
        with self.assertRaisesRegex(ValueError,"OVERLAY_HASH"):
            load_overlay({"prior_binding_rows_sha256":BINDING_PIN,"feature_sha256":FEATURE_SHA,"overlay_rows":{"5":[]}},[])
