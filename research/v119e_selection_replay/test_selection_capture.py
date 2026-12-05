import unittest
import numpy as np
from selection_capture import Capture

class Tests(unittest.TestCase):
    def fixture(self):
        c=Capture(); c.key('twse','2330','d',[.1,.2]); c.key('twse','2317','d',[float('nan'),.3]); c.key('tpex','3001','d',[.4,.5]); return c
    def begin(self,c): c.begin('d',5,'technical12','annual',np.array([.1,np.nan,.4]),np.array([0,0,1]))
    def runbook(self):
        c=self.fixture();self.begin(c);c.select('twse',[0,1],np.array([.1,np.nan,.4]));c.select('tpex',[2],np.array([.1,np.nan,.4]));r=[dict(market='twse',selected_rows=2,selected_missing=1,selected_mean=None),dict(market='tpex',selected_rows=1,selected_missing=0,selected_mean=.4)];[c.window(x) for x in r];c.end();return c,r
    def test_parity(self):
        c,r=self.runbook();o=c.finish([],r,[],dict(fits=[],window_records=r,summaries=[]));self.assertEqual(o['selected_occurrences'],3);self.assertEqual(o['missing_occurrences'],1);self.assertEqual(o['model_release'],'BLOCKED');self.assertNotIn('2330',str(o))
    def test_determinism(self): self.assertEqual(self.runbook()[0].digest.hexdigest(),self.runbook()[0].digest.hexdigest())
    def test_label_order(self):
        c=self.fixture()
        with self.assertRaisesRegex(ValueError,'LABEL_MARKET_ALIGNMENT'):c.begin('d',5,'technical12','annual',np.array([.4,np.nan,.1]),np.array([0,0,1]))
    def test_market(self):
        c=self.fixture();self.begin(c)
        with self.assertRaises(ValueError):c.select('twse',[2],np.array([.1,np.nan,.4]))
    def test_missing_not_zero(self):
        c=self.fixture();self.begin(c);c.select('twse',[1],np.array([.1,np.nan,.4]))
        with self.assertRaises(ValueError):c.window(dict(market='twse',selected_rows=1,selected_missing=0,selected_mean=0))
    def test_parent_mismatch(self):
        c,r=self.runbook()
        with self.assertRaisesRegex(ValueError,'PARENT_REPLAY_MISMATCH'):c.finish([],r,[],dict(fits=[],window_records=[],summaries=[]))
    def test_exclusions(self):
        for s in ('1589','1808'):
            with self.assertRaises(ValueError):Capture().key('twse',s,'d',[0,0])
    def test_duplicate(self):
        c=self.fixture();self.begin(c)
        with self.assertRaises(ValueError):c.select('twse',[0,0],np.array([.1,np.nan,.4]))
    def test_empty(self):
        c=self.fixture();self.begin(c);c.window(dict(market='twse',selected_rows=0,selected_missing=0,selected_mean=None));c.end();self.assertEqual(c.windows,1)
    def test_safety_probe(self):
        c=Capture();c.select('twse',[0],[.1]);self.assertEqual(c.pending,{})
if __name__=='__main__':unittest.main()
