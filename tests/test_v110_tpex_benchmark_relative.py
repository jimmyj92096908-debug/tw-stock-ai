import copy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from scripts import v110_tpex_benchmark_relative as o
from tests.test_v110_tpex_sector_momentum import CAL,rows

class Relative(unittest.TestCase):
    def test_growth_ratio_and_warmup(self):
        factors=o.n.features(rows(),CAL)["rows"]
        idx={day:Decimal(100+i*2) for i,day in enumerate(CAL)}
        z=o.overlay(factors,CAL,idx)
        a=next(r for r in z["rows"] if r["date"]==CAL[20] and r["sector_label"]=="A")
        self.assertEqual(a["windows"]["20"]["price_relative_return_percent"],"-14.28571429")
        self.assertEqual(a["windows"]["20"]["relative_direction"],"UNDERPERFORM")
        self.assertIsNone(a["windows"]["20"]["total_return_relative_percent"])
        self.assertIsNone(a["windows"]["60"])
        b=next(r for r in z["rows"] if r["date"]==CAL[20] and r["sector_label"]=="B")
        self.assertEqual(b["windows"]["20"]["relative_direction"],"TIE")
        self.assertEqual(z["relative_window_counts"]["20"],112*3)
        self.assertFalse(a["model_admitted"])

    def test_prefix(self):
        idx={day:Decimal(100+i) for i,day in enumerate(CAL)}
        a=o.overlay(o.n.features(rows(extra=True),CAL)["rows"],CAL,idx)
        short=CAL[:126]
        b=o.overlay(o.n.features(rows(short,extra=True),short)["rows"],short,{d:idx[d] for d in short})
        self.assertEqual([r for r in a["rows"] if r["date"]<=short[-1]],b["rows"])

    def test_missing_benchmark_and_tampered_factor(self):
        factors=o.n.features(rows(),CAL)["rows"]
        idx={d:Decimal(100) for d in CAL}
        with self.assertRaisesRegex(ValueError,"BENCHMARK_CALENDAR"):
            o.overlay(factors,CAL,{d:idx[d] for d in CAL[:-1]})
        bad=copy.deepcopy(factors)
        a=next(r for r in bad if r["date"]==CAL[20] and r["sector_label"]=="A")
        a["windows"]["20"]["price"]["return_percent"]="999"
        with self.assertRaisesRegex(ValueError,"PRICE_RETURN_PARITY"):
            o.overlay(bad,CAL,idx)

    def test_cache_replay_and_close_mismatch(self):
        cal=["2021-11-23"]
        dual={"rows":[{"date":cal[0],"otc_metrics":{"close":"100.00"}}],
            "price_index_not_total_return":True,"historical_availability_verified":False}
        scan={"status":"V109D_HISTORY_COMPLETE","saved_months":61,"matched_months":61,
            "matched_reference_sessions":1216,"http_request_attempts":0,"new_saved_months":0,
            "cache_bytes":104314,"stop_reason":None,"closes":{cal[0]:"100"},
            "profiles":{"2021-11":{"fields":o.a.e.SCHEMA,"close_field":"收市"}}}
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/o.d.STORE).mkdir()
            with patch.object(o.d,"batch",return_value=scan) as fn:
                self.assertEqual(o.benchmark(root,cal,dual),{cal[0]:Decimal(100)})
                self.assertEqual(fn.call_args.args[2],0)
                self.assertIs(fn.call_args.kwargs["fetcher"],o.no_network)
                dual["rows"][0]["otc_metrics"]["close"]="101"
                with self.assertRaisesRegex(ValueError,"OTC_CLOSE_PARITY"):
                    o.benchmark(root,cal,dual)
            (root/(o.d.STORE+".lock")).write_bytes(b"locked")
            with self.assertRaisesRegex(ValueError,"CACHE_SCOPE"):
                o.benchmark(root,cal,dual)

if __name__=="__main__":unittest.main()
