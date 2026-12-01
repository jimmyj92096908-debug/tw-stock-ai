import unittest
from unittest.mock import patch
from pathlib import Path
from scripts import v51_first_commit_audit as a

class FirstCommitAudit(unittest.TestCase):
    def receipts(self):
        return [{"market":m,"date":a.SIGNAL,"status":"ARITHMETIC_CANDIDATE",
                 "raw_sha256":sha,"size":size,"captured_at_utc":stamp,
                 "counts":{"ARITHMETIC_MATCH":count}} for m,(sha,size,stamp,count) in a.PINS.items()]

    def test_replay_both(self):
        recs=self.receipts()
        with patch.object(a,"replay_saved",side_effect=[(b"a",{}),(b"b",{})]) as replay,patch.object(a,"inspect",side_effect=[r["counts"] for r in recs]),patch.object(a,"decode",side_effect=["A","B"]):
            self.assertEqual(a.replay_chip(Path("."),recs),{"twse":"A","tpex":"B"})
        self.assertEqual(replay.call_count,2)
        self.assertEqual(replay.call_args_list[0].args[1]["kind"],"institutional")

    def test_pin_and_order_fail(self):
        recs=self.receipts()
        with patch.object(a,"replay_saved") as replay:
            with self.assertRaisesRegex(ValueError,"FIRST_CHIP_ROSTER"):
                a.replay_chip(Path("."),recs[::-1])
            recs[0]["size"]+=1
            with self.assertRaisesRegex(ValueError,"FIRST_CHIP_PIN"):
                a.replay_chip(Path("."),recs)
            replay.assert_not_called()

    def test_arithmetic_drift(self):
        with patch.object(a,"replay_saved",return_value=(b"x",{})),patch.object(a,"inspect",return_value={"ARITHMETIC_MATCH":1}):
            with self.assertRaisesRegex(ValueError,"FIRST_CHIP_ARITHMETIC"):
                a.replay_chip(Path("."),self.receipts())
