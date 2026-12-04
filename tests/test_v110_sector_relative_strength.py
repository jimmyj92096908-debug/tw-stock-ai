import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v110_sector_relative_strength as v

A="半導體類指數";B="航運類指數"
def fixture(n=125):
    cal=[(date(2022,1,1)+timedelta(days=j)).isoformat() for j in range(n)]
    idx={d:v.D(100+j) for j,d in enumerate(cal)}
    records={d:{A:v.D(100+2*j),B:v.D(100)} for j,d in enumerate(cal)}
    return cal,idx,records
def row(rows,day,label=A):
    return next(x for x in rows if x["date"]==day and x["sector_label"]==label)

class RelativeStrength(unittest.TestCase):
    def test_parent_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V110B_PARENT_SHA"):
            v.gate(Path("."))
    def test_growth_ratio(self):
        x=v.factor([v.D(100)]*20+[v.D(132)],[v.D(100)]*20+[v.D(110)],20)
        self.assertEqual(x["relative_return_percent"],20)
        self.assertEqual(x["sector_return_percent"],32)
        self.assertEqual(x["market_return_percent"],10)
        self.assertTrue(x["above_ma"])
    def test_relative_not_absolute(self):
        x=v.factor([v.D(100)]*20+[v.D(90)],[v.D(100)]*20+[v.D(80)],20)
        self.assertEqual(x["relative_return_percent"],12.5)
        self.assertEqual(x["relative_direction"],"OUTPERFORM")
        self.assertFalse(x["positive_absolute_return"])
    def test_warmup_and_counts(self):
        cal,idx,records=fixture()
        rows=v.integrate(cal,idx,records)
        self.assertEqual(len(rows),250)
        self.assertIsNone(row(rows,cal[19])["windows"]["20"])
        self.assertIsNotNone(row(rows,cal[20])["windows"]["20"])
        self.assertIsNone(row(rows,cal[119])["windows"]["120"])
        self.assertIsNotNone(row(rows,cal[120])["windows"]["120"])
        self.assertEqual([v.summarize(rows)[str(w)]["candidate_rows"] for w in v.WINDOWS],[210,130,10])
    def test_missing_session_resets_all(self):
        cal,idx,records=fixture();del records[cal[100]]
        rows=v.integrate(cal,idx,records)
        self.assertIsNone(row(rows,cal[120])["windows"]["20"])
        self.assertIsNotNone(row(rows,cal[121])["windows"]["20"])
        self.assertIsNone(row(rows,cal[-1])["windows"]["60"])
    def test_missing_label_resets_only_that_label(self):
        cal,idx,records=fixture();del records[cal[100]][A]
        rows=v.integrate(cal,idx,records)
        self.assertIsNone(row(rows,cal[-1])["windows"]["60"])
        self.assertIsNotNone(row(rows,cal[-1],B)["windows"]["120"])
    def test_no_alias_splicing(self):
        cal,idx,records=fixture()
        for d in cal[100:]:records[d]["觀光餐旅類指數"]=records[d].pop(A)
        rows=v.integrate(cal,idx,records)
        self.assertIsNone(row(rows,cal[-1],"觀光餐旅類指數")["windows"]["60"])
    def test_prefix_invariance(self):
        cal,idx,records=fixture()
        rows=v.integrate(cal,idx,records)
        short=cal[:80]
        self.assertEqual([r for r in rows if r["date"]<=short[-1]],v.integrate(short,{d:idx[d] for d in short},{d:records[d] for d in short}))
        self.assertTrue(all(r["model_admitted"] is False and r["historical_available_at"] is None for r in rows))
    def test_unknown_and_bad_values(self):
        cal,idx,records=fixture()
        for bad in (v.D(0),v.D("NaN"),1):
            with self.assertRaisesRegex(ValueError,"SECTOR_PRICE"):
                v.integrate(cal,idx,{cal[0]:{A:bad}})
        with self.assertRaisesRegex(ValueError,"SECTOR_PRICE"):
            v.integrate(cal,idx,{cal[0]:{"未知":v.D(1)}})
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            v.integrate(cal,idx,{"1900-01-01":{A:v.D(1)}})
    def test_latest_valid_not_latest_observation(self):
        cal,idx,records=fixture()
        subset={d:records[d] for d in [*cal[:121],cal[-1]]}
        x=v.summarize(v.integrate(cal,idx,subset))
        self.assertEqual(x["120"]["latest_valid_date"],cal[120])
        self.assertEqual(x["120"]["candidate_rows"],2)
    def test_replay_manifest(self):
        import tempfile
        cal,idx,_=fixture(147)
        dates=[cal[0],cal[-2],cal[-1]]
        good={"status":v.b.GOOD,"sector_count":1,"sector_closes":{A:"100"},"unclassified_index_labels":[]}
        rec={"sha256":"0"*64,"bytes":10}
        prior={d:(rec,good) for d in dates}
        manifest=[{"date":d,**rec,"status":v.b.GOOD,"sector_count":1} for d in cal]
        r={"manifest":manifest,"cache_bytes":0,"sector_label_session_counts":{A:147},"unclassified_label_session_counts":{},"sector_candidate_rows":147}
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp)
            for d in cal:
                if d not in prior:(store/d).mkdir()
            with patch.object(v.b,"PILOT_DATES",tuple(dates)),patch.object(v.b,"read_job",return_value=(rec,good)):
                self.assertEqual(len(v.replay(store,cal,idx,prior,r)),147)
                manifest[1]["sha256"]="1"*64
                with self.assertRaisesRegex(ValueError,"MANIFEST_PARITY"):v.replay(store,cal,idx,prior,r)
if __name__=="__main__":unittest.main()
