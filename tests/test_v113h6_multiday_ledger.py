import unittest
from copy import deepcopy
from scripts import v113h6_multiday_ledger as h
from tests.test_v113h2_ledger_continuation import candidate,parent

def setup(horizon=5,latest=False):
    w,s=candidate(horizon,latest)
    fresh=s.pop(h.l.DAY)
    for day in h.h.c.schedule():s[day]=deepcopy(fresh)
    old=parent(w,s)
    return {"windows":[w]},s,[old]

def prefix(s,day):
    return {k:s[k] for k in [*h.d.DATES,*h.h.c.schedule()[:h.h.c.schedule().index(day)+1]]}

def replay(reg,s,old,n):
    for day in h.h.c.schedule()[:n]:old=h.step(reg,old,prefix(s,day),day)
    return old

class Multiday(unittest.TestCase):
    def test_first_day_parity(self):
        reg,s,old=setup()
        day=h.h.c.schedule()[0]
        before=deepcopy(old)
        self.assertEqual(h.step(reg,old,prefix(s,day),day)[0],
            h.l.append_window(reg["windows"][0],old[0],prefix(s,day)))
        self.assertEqual(old,before)

    def test_completed_window_is_immutable(self):
        reg,s,old=setup()
        first=replay(reg,s,old,1)
        self.assertTrue(first[0]["quote_liquidation_complete"])
        for day in h.h.c.schedule()[1:]:s[day]={"must_not_read":True}
        self.assertEqual(replay(reg,s,old,18),first)
        self.assertEqual(len(first[0]["quote_nav_curve"]),5)

    def test_twenty_day_boundary(self):
        reg,s,old=setup(20)
        pending=replay(reg,s,old,15)[0]
        self.assertIsNone(pending["endpoint_date_candidate"])
        end=replay(reg,s,old,16)[0]
        self.assertEqual(end["endpoint_date_candidate"],h.h.c.schedule()[15])
        self.assertTrue(end["quote_liquidation_complete"])
        self.assertEqual(len(end["quote_nav_curve"]),20)
        self.assertEqual(replay(reg,s,old,18)[0],end)
        self.assertEqual(end["hypothetical_final_equity_cents"],end["initial_cents"]+
            sum(r["hypothetical_closed_pnl_cents"] for r in end["rows"]))
        self.assertFalse(end["settled"])

    def test_late_signal_pending_beyond_scope(self):
        reg,s,old=setup(20,True)
        r=replay(reg,s,old,18)[0]
        self.assertIsNone(r["endpoint_date_candidate"])
        self.assertEqual(len(r["quote_nav_curve"]),18)
        self.assertIsNone(h.endpoint_plan(reg)[0]["candidate_endpoint"])

    def test_late_entry_immutable_and_gap_sticky(self):
        reg,s,old=setup(5,True)
        dates=h.h.c.schedule()
        first=replay(reg,s,old,1)[0]
        s[dates[1]]["affected"].add(("twse","2330"))
        r=replay(reg,s,old,6)[0]
        self.assertEqual(r["endpoint_date_candidate"],dates[4])
        self.assertEqual(r["rows"][0]["hypothetical_quantity"],first["rows"][0]["hypothetical_quantity"])
        self.assertEqual(r["rows"][0]["marks"][0],first["rows"][0]["marks"][0])
        self.assertTrue(all(m["market_value_cents"] is None for m in r["rows"][0]["marks"][1:]))
        self.assertFalse(r["quote_liquidation_complete"])
        self.assertIsNone(r["hypothetical_net_return"])

    def test_missing_date_and_bad_parent(self):
        reg,s,old=setup()
        day=h.h.c.schedule()[1]
        broken=prefix(s,day);del broken[h.h.c.schedule()[0]]
        with self.assertRaisesRegex(ValueError,"SOURCE_SCOPE"):h.step(reg,old,broken,day)
        old[0]["rows"][0]["hypothetical_quantity"]+=1
        day=h.h.c.schedule()[0]
        with self.assertRaisesRegex(ValueError,"PARENT_WINDOW_DIGEST"):h.step(reg,old,prefix(s,day),day)

if __name__=="__main__":unittest.main()
