import unittest
import json
from scripts import v60_validation_monthly_pilot as p

class MonthlyPilot(unittest.TestCase):
    def test_edge_priority_and_dedup(self):
        groups={("twse","2025-01-03"):{"2330","2317"},("twse","2025-01-06"):{"2330"},("tpex","2025-01-03"):{"6488"}}
        refs={(m,s,d):{(5,m,s,"2025-01-02")} for (m,d),ss in groups.items() for s in ss}
        rows=p.targets(groups,refs,{("twse","2317","2025-01-03")})
        self.assertEqual([r["stock_id"] for r in rows],["2317","2330"])
        self.assertEqual(len(rows[1]["dates"]),2)
        cache={(r["stock_id"],r["month"]):({d:"no_matched_month" for d in r["dates"]},0) for r in rows}
        cache["2317","2025-01"]=({"2025-01-03":"no_row_in_matched_month"},1)
        self.assertEqual(p.choose(rows,cache),rows[1:])

    def test_bounded_batch(self):
        rows=[{"stock_id":str(2000+i),"month":"2025-01","dates":["2025-01-03"]} for i in range(10)]
        cache={(r["stock_id"],r["month"]):({"2025-01-03":"no_matched_month"},0) for r in rows}
        self.assertEqual(len(p.choose(rows,cache)),8)
        cache.pop(("2000","2025-01"))
        with self.assertRaisesRegex(ValueError,"MONTH_CACHE_TARGET_PARITY"):
            p.choose(rows,cache)

    def test_no_data_not_suspension(self):
        j={"stock_id":"2330","month":"2025-01","dates":["2025-01-03"]}
        self.assertEqual(p.inspect(b'{"stat":"no data"}',j)["2025-01-03"]["status"],"UNVERIFIED_NO_DATA_OR_ERROR")
        with self.assertRaisesRegex(ValueError,"MONTH_BODY_LIMIT"):
            p.inspect(b"",j)

    def test_month_identity_and_positive_volume(self):
        j={"stock_id":"2330","month":"2025-01","dates":["2025-01-03","2025-01-06","2025-01-07"]}
        obj={"stat":"OK","title":"114年01月 2330 台積電 各日成交資訊",
             "fields":["日期","開盤價","最高價","最低價","收盤價","成交股數"],
             "data":[["114/01/03","100","102","99","101","1000"],["114/01/06","100","102","99","101","0"]]}
        body=json.dumps(obj).encode()
        r=p.inspect(body,j)
        self.assertEqual(r["2025-01-03"]["status"],"POSITIVE_VOLUME_PRICE_CANDIDATE")
        self.assertEqual(r["2025-01-06"]["status"],"UNPRICED_OR_ZERO_VOLUME")
        self.assertEqual(r["2025-01-07"]["status"],"NO_ROW")
        with self.assertRaisesRegex(ValueError,"MONTH_IDENTITY"):
            p.inspect(body,{**j,"stock_id":"2317"})
