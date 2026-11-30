import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from cryptography.exceptions import InvalidTag
from scripts.v51_raw_factor_snapshot import vectors,FeatureAccumulator,build,readback
from scripts.v51_research_snapshot import write_snapshot
from tests.test_v51_technical_research import DAYS,KEY,row

def bars(days):
    return [{"market":"twse","stock_id":"2330","trade_date":d,
             "open":100+i%11,"high":102+i%11,"low":98+i%11,"close":101+i%11,"volume":1000+i}
            for i,d in enumerate(days)]

class RawFactor(unittest.TestCase):
    def test_prefix_and_future_mutation(self):
        r=bars(DAYS)
        original=list(vectors(r))
        self.assertEqual(len(original),11)
        self.assertEqual(original[:6],list(vectors(r[:245])))
        changed=r[:245]+[dict(x,open=1,high=2,low=1,close=2) for x in r[245:]]
        self.assertEqual(original[:6],list(vectors(changed))[:6])
        self.assertEqual(len(original[0][3]),12)
    def test_gap_prevents_warmup(self):
        out=[]
        a=FeatureAccumulator(DAYS,out.append)
        for i,d in enumerate(DAYS):
            if i!=120:
                a.consume(row(d))
        a.flush()
        self.assertEqual(out,[])
    def test_encrypted_roundtrip_and_wrong_input_cleanup(self):
        with TemporaryDirectory() as root:
            src=Path(root)/"src.v51enc"
            dest=Path(root)/"features.v51fenc"
            rows=[row(d) for d in DAYS]
            counts={"twse":250}
            footer=write_snapshot(src,KEY,rows,DAYS,counts)
            with self.assertRaises(ValueError):
                build(src,dest,KEY,DAYS,counts,"0"*64,{"twse":11})
            self.assertFalse(dest.exists())
            self.assertEqual(list(Path(root).glob("*.partial-*")),[])
            r=build(src,dest,KEY,DAYS,counts,footer["rows_sha256"],{"twse":11})
            self.assertEqual(r,readback(dest,KEY,DAYS,footer["rows_sha256"],{"twse":11}))
            with self.assertRaises(FileExistsError):
                build(src,dest,KEY,DAYS,counts,footer["rows_sha256"],{"twse":11})
            with self.assertRaises(InvalidTag):
                readback(dest,"cd"*32,DAYS,footer["rows_sha256"],{"twse":11})
            dest.write_bytes(dest.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                readback(dest,KEY,DAYS,footer["rows_sha256"],{"twse":11})
