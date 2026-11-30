import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_action_history_pilot import plan,parameters,inspect,pilot,OUTPUT

def payload(d="111/06/15"):
    return json.dumps({"stat":"OK","fields":["資料日期","股票代號","權/息","現金股利"],
                       "data":[[d,"2330","息","2"]]},ensure_ascii=False).encode()
class HistoryPilot(unittest.TestCase):
    def test_plan_and_parameters(self):
        t=plan()
        self.assertEqual(len(t),12)
        self.assertEqual(len(set(t)),12)
        self.assertEqual(parameters("twse",date(2022,6,1),date(2022,6,30))["startDate"],"20220601")
        self.assertEqual(parameters("tpex",date(2022,6,1),date(2022,6,30))["endDate"],"2022/06/30")
    def test_strict_window_and_non_ok(self):
        a,b=date(2022,6,1),date(2022,6,30)
        status,events,n,outside=inspect(payload(),"twse","ex",a,b)
        self.assertEqual(status,"parsed_nonempty")
        self.assertEqual(events[0][0],("twse","2330","2022-06-15","CASH_DIVIDEND_CANDIDATE"))
        self.assertEqual(inspect(payload("111/07/01"),"twse","ex",a,b),("outside_requested_period",[],1,1))
        self.assertEqual(inspect(b'{"stat":"no data"}',"twse","ex",a,b)[0],"unverified_status")
    def test_isolation_and_replay_block(self):
        with TemporaryDirectory() as root:
            calls=[]
            def fetch(m,k,a,b):
                calls.append((m,k,a,b))
                return b'{"stat":"no data"}'
            kwargs={"fetcher":fetch,"pause":lambda _:None,"baseline_reader":lambda *_:set()}
            r=pilot(root,**kwargs)
            self.assertEqual(r["http_request_attempts"],12)
            self.assertEqual(r["outcomes"],{"unverified_status":12})
            self.assertEqual(r["approved_training_rows"],0)
            self.assertEqual(len(list((Path(root)/OUTPUT).glob("*.response.json"))),12)
            with self.assertRaises(FileExistsError):
                pilot(root,**kwargs)
            self.assertEqual(len(calls),12)
    def test_stop_on_transport_failure(self):
        with TemporaryDirectory() as root:
            def fail(*args):
                raise ValueError("HTTP_STATUS")
            r=pilot(root,fetcher=fail,pause=lambda _:None,baseline_reader=lambda *_:set())
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["status"],"ACTION_HISTORY_PILOT_PARTIAL")
