import gzip
import unittest
from datetime import date,timedelta
from scripts.v51_daily_queue_advance import advance_queue,normalized_next,queries
from scripts.v51_institutional_daily_windows import TWSE_FIELDS,TPEX_FIELDS
from scripts.v51_continuation_seed import enc

class QueueAdvance(unittest.TestCase):
    def fixture(self):
        d="2026-12-01"
        dates=[(date.fromisoformat(d)-timedelta(days=i)).isoformat() for i in range(20,0,-1)]
        tw=lambda s:[s,"test"]+[0]*17
        tp=lambda s:[s,"test"]+[0]*22
        bodies={"twse":{"date":"20261201","stat":"OK","fields":list(TWSE_FIELDS),"data":[tw("2330"),tw("2317")]},
                "tpex":{"date":"20261201","stat":"ok","tables":[{"date":"115/12/01","fields":list(TPEX_FIELDS),"columnNum":25,"data":[tp("6488")]},{}]}}
        q=[["tpex","6488",[[2,3,4]]*19],["twse","2330",[[1,2,3]]*20],["twse","2454",[[1,1,1]]*20]]
        return dates,d,q,bodies
    def test_exact_shift_and_missing_stock(self):
        dates,d,q,bodies=self.fixture()
        state,sums,stats=advance_queue(dates,d,q,bodies,minimum=1)
        self.assertEqual(sums,{("twse","2330"):(19,38,57),("tpex","6488"):(38,57,76)})
        self.assertEqual(state,[["tpex","6488",[[2,3,4]]*19+[[0,0,0]]],["twse","2317",[[0,0,0]]],["twse","2330",[[1,2,3]]*19+[[0,0,0]]]])
        self.assertEqual(len(q[1][2]),20)
        self.assertEqual(stats["twse"]["counts"]["ARITHMETIC_MATCH"],2)
    def test_missing_market_date_and_duplicate_queue(self):
        dates,d,q,b=self.fixture()
        with self.assertRaises(ValueError):
            advance_queue(dates,d,q,{"twse":b["twse"]},minimum=1)
        with self.assertRaises(ValueError):
            advance_queue(dates,d,q+[q[-1]],b,minimum=1)
        b["twse"]["date"]="20261130"
        with self.assertRaises(ValueError):
            advance_queue(dates,d,q,b,minimum=1)
    def test_reject_bad_arithmetic(self):
        dates,d,q,b=self.fixture()
        b["twse"]["data"][0][-1]=1
        with self.assertRaisesRegex(ValueError,"QUEUE_DAILY_ARITHMETIC"):
            advance_queue(dates,d,q,b,minimum=1)
    def test_next_chip_uses_new_date_and_volume(self):
        d="2026-12-01"
        r={"market":"twse","stock_id":"2330","raw20":[[str(i),100,100,100] for i in range(19)]+[[d,100,100,200]]}
        packed=[gzip.compress(enc(r),mtime=0)]
        self.assertEqual(normalized_next(packed,{("twse","2330"):(21,42,-21)},d),[["twse","2330",[.01,.02,-.01]]])
        with self.assertRaises(ValueError):
            normalized_next(packed,{},"2026-12-02")
    def test_exact_query_scope(self):
        q=queries("2026-12-01")
        self.assertEqual(q["twse"]["date"],"20261201")
        self.assertEqual(q["twse"]["selectType"],"ALLBUT0999")
        self.assertEqual(q["tpex"]["date"],"115/12/01")
