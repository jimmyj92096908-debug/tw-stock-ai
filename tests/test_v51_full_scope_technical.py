import unittest
from scripts.v51_full_scope_technical import parse_full,witness,signal_bar,full_params

class FullScope(unittest.TestCase):
    def fixture(self,day="115/11/27",scope="含等價、零股、盤後、鉅額交易",volume="12,345"):
        return (f"<h1>上櫃股票行情({scope}) 資料日期:{day}</h1><table>"
                "<tr><th>代號</th><th>收盤</th><th>開盤</th><th>最高</th><th>最低</th><th>成交股數</th></tr>"
                f"<tr><td>6488</td><td>11</td><td>10</td><td>12</td><td>9</td><td>{volume}</td></tr></table>").encode()
    def test_exact_dated_full_scope(self):
        r=parse_full(self.fixture(),"2026-11-27",minimum=1)
        self.assertEqual(r["tpex","6488"]["volume"],12345)
        self.assertEqual(full_params("2026-11-27")["d"],"115/11/27")
    def test_wrong_date_scope_or_fraction(self):
        for raw in (self.fixture(day="115/11/30"),self.fixture(scope="不含定價"),self.fixture(volume="1.5")):
            with self.assertRaises(ValueError):
                parse_full(raw,"2026-11-27",minimum=1)
    def test_volume_witness_and_signal_guard(self):
        a=parse_full(self.fixture(),"2026-11-27",minimum=1)["tpex","6488"]
        b=dict(a,volume=12000)
        self.assertEqual(witness("100000,120000,90000,110000,12345",a,b),"FULL_EXACT_SHARES")
        self.assertEqual(witness("100000,120000,90000,110000,12000",a,b),"FULL_VOLUME_MISMATCH")
        self.assertEqual(witness("100000,120000,90000,110000,12345",a,dict(b,volume=13000)),"FULL_BELOW_REGULAR")
        self.assertEqual(signal_bar(a,b)["volume"],12345)
        self.assertIsNone(signal_bar(a,dict(b,close=10)))
    def test_minimum_and_duplicate(self):
        with self.assertRaisesRegex(ValueError,"FULL_COVERAGE"):
            parse_full(self.fixture(),"2026-11-27")
        raw=self.fixture().replace(b"</table>",b"<tr><td>6488</td><td>11</td><td>10</td><td>12</td><td>9</td><td>12345</td></tr></table>")
        with self.assertRaisesRegex(ValueError,"FULL_ROW_IDENTITY"):
            parse_full(raw,"2026-11-27",minimum=1)
