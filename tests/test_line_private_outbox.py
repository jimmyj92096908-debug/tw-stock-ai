import os
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import psycopg
from src.line_private_outbox import send_private_report
from src.send_line_report import load_strategy_rankings, format_report

DSN = "postgresql://line_test:line_test@127.0.0.1:5432/line_test"
DATA = {"trade_date": date(2026,11,19), "recipients":["U"+"a"*32]}


class StrategyTests(unittest.TestCase):
    def test_independent_queries_and_dates(self):
        cur = Mock()
        cur.fetchall.side_effect = [[{"stock_id":"1111"}],[{"stock_id":"2222"}],[{"stock_id":"3333"}]]
        ranks = load_strategy_rankings(cur, DATA["trade_date"])
        for field, sid, call in zip(ranks, ("1111","2222","3333"),cur.execute.call_args_list):
            self.assertEqual(ranks[field][0]["stock_id"],sid)
            self.assertIn("ORDER BY c."+field,call.args[0])
            self.assertIn("c.as_of_date=p.trade_date",call.args[0])
            self.assertIn("NOT IN ('1589','1808')",call.args[0])
            self.assertEqual(call.args[1],(DATA["trade_date"],))
        self.assertEqual(cur.execute.call_count,3)

    def test_no_date_means_no_query(self):
        cur=Mock()
        self.assertEqual(load_strategy_rankings(cur,None),{"short_term_score":[],"swing_score":[],"long_term_score":[]})
        cur.execute.assert_not_called()

    def test_format_has_strategy_and_no_predictions(self):
        data=dict(DATA,score_date=DATA["trade_date"], universe={"twse":1},prices={"twse":1},
                  scores={"scored":1,"avg_coverage":1,"chip_integrated":0},
                  institutional={"latest_date":None,"rows":0},margin={"latest_date":None,"rows":0},
                  top=[],strategy_rankings={"short_term_score":[{"stock_id":"1111","stock_name":"測試","strategy_score":80}]})
        msg=format_report(data)
        self.assertIn("短線評分觀察前3",msg)
        self.assertIn("1111 測試",msg)
        self.assertIn("尚未核准正式預測",msg)
        self.assertIn("波段評分觀察前3",msg)
        self.assertLessEqual(len(msg),4900)


@unittest.skipUnless(os.environ.get("LINE_TEST_LOCAL_POSTGRES")=="1","isolated localhost CI only")
class OutboxPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Fixed disposable DSN; never use DATABASE_URL or a real account.
        with psycopg.connect(DSN) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS public.line_messages (
                event_id text PRIMARY KEY,line_user_id text,message_type text,message_text text)""")
            conn.execute((Path(__file__).resolve().parents[1]/"sql/line_daily_push_outbox.sql").read_text(encoding="utf-8"))
    def setUp(self):
        with psycopg.connect(DSN) as conn:
            conn.execute("TRUNCATE public.line_daily_push_outbox,public.line_messages")
    def row(self):
        with psycopg.connect(DSN) as conn:
            return conn.execute("SELECT retry_key,state,attempts FROM public.line_daily_push_outbox").fetchone()

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_restart_uses_same_key_and_skips_after_acceptance(self,push,quota):
        push.side_effect=[RuntimeError("uncertain"),Mock(status_code=200)]
        with self.assertRaisesRegex(RuntimeError,"uncertain"):
            send_private_report(DSN,"mock",DATA,"report")
        key,state,attempts=self.row()
        self.assertEqual((state,attempts),("pending",1))
        self.assertEqual(send_private_report(DSN,"mock",DATA,"report"),1)
        self.assertEqual(send_private_report(DSN,"mock",DATA,"report"),0)
        self.assertEqual(self.row(),(key,"accepted",2))
        self.assertEqual([x.kwargs["retry_key"] for x in push.call_args_list],[key,key])

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_changed_payload_and_expired_key_block(self,push,quota):
        push.side_effect=RuntimeError("uncertain")
        with self.assertRaises(RuntimeError):
            send_private_report(DSN,"mock",DATA,"original")
        with self.assertRaisesRegex(RuntimeError,"reconciliation"):
            send_private_report(DSN,"mock",DATA,"changed")
        with psycopg.connect(DSN) as conn:
            conn.execute("UPDATE public.line_daily_push_outbox SET created_at=clock_timestamp()-interval '24 hours'")
        with self.assertRaisesRegex(RuntimeError,"reconciliation"):
            send_private_report(DSN,"mock",DATA,"original")
        self.assertEqual(push.call_count,1)

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_attempt_cap_and_quota(self,push,quota):
        quota.side_effect=RuntimeError("quota")
        with self.assertRaisesRegex(RuntimeError,"quota"):
            send_private_report(DSN,"mock",DATA,"report")
        self.assertEqual(self.row()[2],0)
        quota.side_effect=None
        push.side_effect=RuntimeError("uncertain")
        for _ in range(3):
            with self.assertRaisesRegex(RuntimeError,"uncertain"):
                send_private_report(DSN,"mock",DATA,"report")
        with self.assertRaisesRegex(RuntimeError,"reconciliation"):
            send_private_report(DSN,"mock",DATA,"report")
        self.assertEqual(push.call_count,3)

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_rejected_blocks_restart(self,push,quota):
        push.return_value=Mock(status_code=429)
        with self.assertRaisesRegex(RuntimeError,"HTTP 429"):
            send_private_report(DSN,"mock",DATA,"report")
        self.assertEqual(self.row()[1: ],("blocked",1))
        with self.assertRaisesRegex(RuntimeError,"reconciliation"):
            send_private_report(DSN,"mock",DATA,"report")
        self.assertEqual(push.call_count,1)

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_legacy_marker_skips(self,push,quota):
        import hashlib
        event="daily-report:2026-11-19:"+hashlib.sha256(DATA["recipients"][0].encode()).hexdigest()[:16]
        with psycopg.connect(DSN) as conn:
            conn.execute("INSERT INTO public.line_messages(event_id) VALUES (%s)",(event,))
        self.assertEqual(send_private_report(DSN,"mock",DATA,"report"),0)
        push.assert_not_called()
        quota.assert_not_called()

    @patch("src.line_private_outbox.check_free_quota")
    @patch("src.line_private_outbox.safe_push")
    def test_concurrent_sender_is_refused(self,push,quota):
        import hashlib
        event="daily-report:2026-11-19:"+hashlib.sha256(DATA["recipients"][0].encode()).hexdigest()[:16]
        with psycopg.connect(DSN) as conn:
            conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))",(event,))
            conn.commit()
            with self.assertRaisesRegex(RuntimeError,"already running"):
                send_private_report(DSN,"mock",DATA,"report")
        push.assert_not_called()
        quota.assert_not_called()
