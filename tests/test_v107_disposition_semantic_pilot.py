import unittest
import json
from scripts import v107_disposition_semantic_pilot as v

A,B=v.p.WINDOWS[0]

def tp_row(**kw):
    row=[1,"112/03/09","3362","先進光",1,"112/03/10~112/03/27","連續3個營業日及沖銷標準","第一次處置",
         "約每5分鐘撮合一次，單筆達10交易單位或多筆累積達30交易單位以上時，收取全部之買進價金或賣出證券。信用交易部分，則收足融資自備款或融券保證金。","116.00","41.88","link"]
    for k,x in kw.items():row[int(k[1:])]=x
    return row

def tp(rows,fields=v.TP):
    return json.dumps({"stat":"ok","date":"20230306~20230310","tables":[{"title":"上櫃處置有價證券","fields":list(fields),"data":rows}]},ensure_ascii=False).encode()

def tw(rows):
    return json.dumps({"stat":"OK","title":"公布處置有價證券資訊 (112/03/06 至 112/03/10)\n資訊更新日期：115/12/03",
        "fields":list(v.TW),"data":rows},ensure_ascii=False).encode()

class SemanticPilot(unittest.TestCase):
    def test_exact_blank_field(self):
        a=v.parse("tpex",tp([tp_row()]),A,B)
        self.assertEqual(a["candidate_rows"],1)
        self.assertEqual(a["candidates"][0]["matching_minutes_candidate"],5)
        self.assertEqual(a["candidates"][0]["scheduled_start"],"2023-03-10")
    def test_placeholder_not_clearance(self):
        empty=[2,"112/03/08","","","","","","","本日無處置資料","","",""]
        a=v.parse("tpex",tp([tp_row(),empty]),A,B)
        self.assertEqual(a["no_new_notice_placeholder_dates"],["2023-03-08"])
        self.assertEqual(a["candidate_rows"],1)
        self.assertTrue(a["empty_announcement_not_normal_trading"])
    def test_carry_in(self):
        a=v.parse("tpex",tp([tp_row(c1="112/02/17",c5="112/02/20~112/03/09")]),A,B)
        self.assertEqual(a["carry_in_overlap_rows"],1)
        self.assertFalse(a["candidates"][0]["announcement_in_window"])
    def test_outside_window_preserved(self):
        a=v.parse("tpex",tp([tp_row(c1="112/02/17",c5="112/02/20~112/03/03")]),A,B)
        self.assertEqual(a["candidate_rows"],0)
        self.assertEqual(len(a["outside_window_rows"]),1)
    def test_announcement_before_future_effective(self):
        a=v.parse("tpex",tp([tp_row(c5="112/03/13~112/03/24")]),A,B)
        self.assertEqual(a["candidate_rows"],1)
        self.assertFalse(a["candidates"][0]["scheduled_interval_overlaps_window"])
    def test_twse_fullwidth_and_all_orders(self):
        r=[1,"112/03/03","2739","寒舍",2,"連續三次","112/03/06～112/03/17","第二次處置",
           "約每二十分鐘撮合一次。所有投資人每日委託買賣時，收取全部之買進價金或賣出證券。","link"]
        a=v.parse("twse",tw([r]),A,B)["candidates"][0]
        self.assertEqual(a["matching_minutes_candidate"],20)
        self.assertEqual(a["precollection_scope_candidate"],"ALL_ORDERS_TEXT")
        self.assertIsNone(a["historical_available_at"])
    def test_threshold_numeric_and_chinese(self):
        for t in ("單筆達10交易單位或多筆累積達30交易單位","單筆達十交易單位或多筆累積達三十交易單位"):
            a=v.measures("約每二分鐘撮合一次，"+t+"以上，收取全部之買進價金或賣出證券。")
            self.assertEqual(a["matching_minutes_candidate"],2)
            self.assertEqual(a["single_order_units_candidate"],10)
            self.assertEqual(a["daily_cumulative_units_candidate"],30)
    def test_unknown_measure(self):
        a=v.measures("其他措施")
        self.assertIsNone(a["matching_minutes_candidate"])
        self.assertIsNone(a["precollection_text_observed"])
        self.assertIsNone(a["full_credit_collateral_text_observed"])
        self.assertIsNone(v.measures("每5分鐘撮合一次；每20分鐘撮合一次")["matching_minutes_candidate"])
    def test_credit_not_general_ban(self):
        a=v.measures(tp_row()[8])
        self.assertTrue(a["full_credit_collateral_text_observed"])
        self.assertTrue(a["exceptions_and_actual_execution_not_verified"])
    def test_wrong_blank_schema(self):
        with self.assertRaisesRegex(ValueError,"EXACT_DISPOSITION_FIELDS"):
            v.parse("tpex",tp([tp_row()],fields=(*v.TP[:-1],"備註")),A,B)
    def test_placeholder_drift(self):
        with self.assertRaisesRegex(ValueError,"PLACEHOLDER_SCHEMA"):
            v.parse("tpex",tp([tp_row(c2="")]),A,B)
    def test_duplicate_notice(self):
        with self.assertRaisesRegex(ValueError,"DUPLICATE_NOTICE_IDENTITY"):
            v.parse("tpex",tp([tp_row(),tp_row()]),A,B)
    def test_interval_order(self):
        with self.assertRaisesRegex(ValueError,"INTERVAL_ORDER"):
            v.parse("tpex",tp([tp_row(c5="112/03/10~112/03/01")]),A,B)
    def test_exclusions_and_nonstock(self):
        a=v.parse("tpex",tp([tp_row(c2="1589"),tp_row(c2="00679B"),tp_row()]),A,B)
        self.assertEqual(a["four_digit_candidates"],1)
        self.assertFalse(a["historical_coverage_verified"])

if __name__=="__main__":
    unittest.main()
