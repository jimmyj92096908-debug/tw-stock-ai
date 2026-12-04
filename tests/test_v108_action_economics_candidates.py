import unittest
from scripts import v108_action_economics_candidates as v

R=("tpex","1799","2022-10-11","CAPITAL_REDUCTION")
E=("tpex","1240","2023-08-30","MIXED_OR_UNKNOWN")
T=("twse","1101","2023-07-11","CASH_DIVIDEND_CANDIDATE")

def html(values=None):
    data=["1799&nbsp/&nbsp易威","111/09/30","111/10/11","700.00000000&nbsp股","0.00000000&nbsp元/股","NA","NA","NA"]
    if values:
        for i,x in values.items():data[i]=x
    return "<table>"+"".join("<tr><th>"+k+":</th><td>"+x+"</td></tr>" for k,x in zip(v.DETAIL_KEYS,data))+"</table>"

def reduction(values=None,reason="彌補虧損"):
    return {"詳細資料":html(values),"最後交易日之收盤價格":"10.50","減資恢復買賣開始日參考價格":"15.00","減資原因":reason}

def ex():
    return dict.fromkeys(v.EX_FIELDS,"0")|{"現金股利":"1","每仟股無償配股":"20","除權息前收盤價":"46.95","除權息參考價":"45.05"}

def tw():
    return {"詳細資料":"1101,20230711","除權息前收盤價":"36.85","除權息參考價":"36.35","權值+息值":"0.499719",
            **dict.fromkeys(v.LEAK_FIELDS,"FUTURE_SECRET_VALUE")}

class Economics(unittest.TestCase):
    def test_observed_reduction(self):
        x=v.candidate(R,reduction())
        self.assertEqual(x["status"],"SIMPLE_REDUCTION_CANDIDATE")
        self.assertEqual(v.D(x["share_multiplier_candidate"]),v.D(".7"))
        self.assertEqual(v.D(x["reference_value_residual_per_old_share"]),0)
    def test_cash_reduction(self):
        x=v.candidate(R,reduction({4:"1.00&nbsp元/股"},"退還股款"))
        self.assertEqual(x["status"],"SIMPLE_REDUCTION_CANDIDATE")
        self.assertEqual(v.D(x["reference_value_residual_per_old_share"]),1)
    def test_complex_reduction(self):
        x=v.candidate(R,reduction({5:"10000",6:"10",7:"20"}))
        self.assertEqual(x["status"],"COMPLEX_REDUCTION_REVIEW")
        self.assertIsNone(x["reference_value_residual_per_old_share"])
    def test_identity_date_unit(self):
        for values,error in (({0:"2330/其他"},"DETAIL_ISSUER"),({2:"111/10/12"},"DETAIL_DATE_PARITY"),
                             ({3:"700元"},"DETAIL_AMOUNT"),({3:"0股"},"EXCHANGE_RATIO")):
            with self.subTest(values=values),self.assertRaisesRegex(ValueError,error):
                v.candidate(R,reduction(values))
    def test_unexpected_markup(self):
        for x in (html().replace("<td>","<td><b>",1),html()+html(),html().replace("<table>","<table id='x'>",1)):
            with self.assertRaises(ValueError):v.detail(x)
    def test_mixed_dividend(self):
        x=v.candidate(E,ex())
        self.assertEqual(x["status"],"SIMPLE_EX_CANDIDATE")
        self.assertEqual(v.D(x["share_multiplier_candidate"]),v.D("1.02"))
        self.assertEqual(v.D(x["reference_value_residual_per_old_share"]),v.D(".001"))
    def test_missing_or_subscription(self):
        for key,value in (("現金增資股數","10000"),("現金股利",None),("原股東認購股數","NA")):
            x=v.candidate(E,ex()|{key:value})
            self.assertEqual(x["status"],"SUBSCRIPTION_OR_MISSING_REVIEW")
            self.assertIsNone(x["reference_value_residual_per_old_share"])
    def test_combined_value_not_cash(self):
        x=v.candidate(T,tw())
        self.assertIsNone(x["cash_per_old_share"])
        self.assertEqual(x["combined_rights_dividend_value_not_cash"],"0.499719")
        self.assertEqual(x["detail_query_date_candidate"],T[2])
        self.assertNotIn("FUTURE_SECRET_VALUE",v.canon(x).decode())
    def test_reduction_pointer(self):
        self.assertEqual(v.pointer("1236  ,20230926","1236","2023-10-11","CAPITAL_REDUCTION"),"2023-09-26")
        with self.assertRaisesRegex(ValueError,"DETAIL_POINTER_DATE"):
            v.pointer("1236,20231011","1236","2023-10-11","CAPITAL_REDUCTION")
    def test_variants_and_leak(self):
        l=v.Ledger({T})
        l.add(T,tw());l.add(T,tw()|{v.LEAK_FIELDS[0]:"another future value"})
        x=next(l.records())
        self.assertEqual(len(x["variants"]),1)
        self.assertEqual(len(x["variants"][0]["source_row_hashes"]),2)
        self.assertFalse(x["model_admitted"])
        self.assertIsNone(x["historical_available_at"])
        self.assertNotIn("future value",v.canon(x).decode())
        l.add(T,tw()|{"權值+息值":"0.5"})
        self.assertEqual(next(l.records())["status"],"ECONOMIC_VARIANTS_REVIEW")
    def test_review_and_conservation(self):
        l=v.Ledger({R,E})
        l.add(R,reduction({0:"bad"}))
        with self.assertRaisesRegex(ValueError,"IDENTITY_CONSERVATION"):list(l.records())
        l.add(E,ex())
        rows=list(l.records())
        self.assertEqual({x["status"] for x in rows},{"SCHEMA_REVIEW","SIMPLE_EX_CANDIDATE"})

if __name__=="__main__":unittest.main()
