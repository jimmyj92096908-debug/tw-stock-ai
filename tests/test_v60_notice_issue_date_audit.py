import unittest

from scripts import v60_notice_issue_date_audit as timing


class NoticeIssueDateTests(unittest.TestCase):
    def test_binds_issue_date_to_document_not_filing_or_effective_date(self):
        body = """<p>股東申報日期 114年7月24日</p>
        <b>發文日期：</b>中華民國114年7月30日
        <b>發文字號：</b>證櫃監字第11400059971號
        <p>證券代號：3290</p><p>停止櫃檯買賣114年8月14日</p>""".encode()
        self.assertEqual(timing.document_issue_date(body, "11400059971", "3290"), "2025-07-30")
        for number, stock in [("11400059971", "329"), ("11402009711", "3290")]:
            with self.subTest(number=number, stock=stock):
                with self.assertRaisesRegex(ValueError, "NOTICE_DISPATCH_IDENTITY"):
                    timing.document_issue_date(body, number, stock)

    def test_same_day_issue_order_and_public_release_are_unverified(self):
        issue = "2025-05-16"
        self.assertEqual(timing.issued_relative_to(issue, "2025-05-15"), "ISSUED_AFTER_CUTOFF")
        self.assertEqual(timing.issued_relative_to(issue, "2025-05-16"),
                         "ISSUED_SAME_DAY_TIME_ORDER_UNVERIFIED")
        self.assertEqual(timing.issued_relative_to(issue, "2025-05-20"),
                         "ISSUED_EARLIER_PUBLICATION_TIME_UNVERIFIED")

    def test_renewed_stop_cannot_explain_a_prior_gap(self):
        first = {"stock_id": "5481", "source_file": "first.html", "issued_date": "2025-05-16",
                 "effective_from": "2025-05-20", "effective_through": None}
        later = {"stock_id": "5481", "source_file": "later.html", "issued_date": "2025-07-01",
                 "effective_from": "2025-07-03", "effective_through": None}
        interval = {"sources": ["first.html", "later.html"]}
        docs = {"first": first, "later": later}
        self.assertEqual(timing.dispatches_for_gap("5481", "2025-05-19", interval, docs), [])
        self.assertEqual(timing.dispatches_for_gap("5481", "2025-06-13", interval, docs), [first])
        self.assertEqual(timing.dispatches_for_gap("5481", "2025-07-02", interval, docs), [first])
        self.assertEqual(timing.dispatches_for_gap("5481", "2025-07-03", interval, docs), [first, later])

    def test_reduction_gap_excludes_resume_day_and_wrong_issuer(self):
        doc = {"stock_id": "3290", "source_file": "reduction.html", "issued_date": "2025-07-30",
               "effective_from": "2025-08-14", "effective_through": "2025-08-22"}
        docs = {"notice": doc}
        interval = {"sources": ["reduction.html"]}
        self.assertEqual(timing.dispatches_for_gap("3290", "2025-08-22", interval, docs), [doc])
        self.assertEqual(timing.dispatches_for_gap("3290", "2025-08-25", interval, docs), [])
        self.assertEqual(timing.dispatches_for_gap("5481", "2025-08-22", interval, docs), [])
