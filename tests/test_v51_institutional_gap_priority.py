import unittest
from datetime import date,timedelta
from scripts.v51_institutional_gap_priority import plan

class GapPriority(unittest.TestCase):
    def test_single_gap_restores_twenty(self):
        c=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(60)]
        r=plan(c,set(c)-{c[25]},1)
        self.assertEqual(r["selected_dates"],[c[25]])
        self.assertEqual(r["additional_calendar_windows_upper_bound"],20)
        self.assertEqual(r["calendar_strict20_dates_after_hypothetical_batch"],41)
    def test_joint_gaps_and_no_double_count(self):
        c=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(60)]
        r=plan(c,set(c)-{c[25],c[26]},2)
        self.assertEqual(r["selected_dates"],[c[25],c[26]])
        self.assertEqual(r["additional_calendar_windows_upper_bound"],21)
        self.assertEqual(sum(x["newly_unlocked_calendar_windows_upper_bound"] for x in r["batch_steps"]),21)
    def test_budget_and_empty(self):
        c=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(10)]
        self.assertFalse(plan(c,set(),2)["selected_dates"])
        self.assertEqual(plan(c,set(c),0)["missing_dates"],0)
        with self.assertRaises(ValueError):
            plan(c,{"2024-01-01"})
