import ast
import hashlib
import unittest
from unittest.mock import patch
from replay_selection import instrument
from selection_capture import Capture

SRC='''import numpy as np
fit_records=[]
records=[]
summaries=[]
def callback(m,s,d,previous,x,y):
    global counter
    counter += 1
def evaluate(score,y,markets):
    output=[]
    for market,number in [('twse',0),('tpex',1)]:
        ix=np.flatnonzero(markets==number)
        selected=ix[np.argsort(-score[ix])[:1]]
        output.append(dict(market=market,selected_rows=len(selected),selected_missing=0,selected_mean=float(y[selected].mean())))
    return output
counter=0
day='2025-01-02'
h=5
modelname='technical12'
cadence='annual'
callback('twse','2330',day,'2025-01-01',[],[.1,.2])
callback('tpex','3001',day,'2025-01-01',[],[.4,.5])
y=np.array([.1,.4]);markets=np.array([0,1]);score=y.copy()
for row in evaluate(score,y,markets):
    records.append(row)
folder=1/0
raise RuntimeError('MUST NOT RUN')
'''
class FakeMask:
    def __init__(self): self.names={name:'masked_id_'+str(num) for num,name in [(77,'callback'),(122,'evaluate'),(129,'selected'),(65,'day'),(73,'h'),(59,'modelname'),(147,'cadence'),(123,'markets'),(164,'folder')]}
    def visit(self,tree):return tree

def pin(source): return hashlib.sha256(('# MASKED STATIC REVIEW ONLY; DO NOT EXECUTE\n'+ast.unparse(ast.parse(source))+'\n').encode()).hexdigest()
class InstrumentTests(unittest.TestCase):
    def test_instrument_end_to_end_synthetic(self):
        with patch('replay_selection.Mask',FakeMask):code=instrument(SRC,pin(SRC))
        records=[dict(market=m,selected_rows=1,selected_missing=0,selected_mean=v) for m,v in [('twse',.1),('tpex',.4)]]
        env={'_v119e_capture':Capture(),'_v119e_parent':dict(fits=[],window_records=records,summaries=[])}
        exec(code,env);self.assertEqual(env['_v119e_result']['windows'],2);self.assertEqual(env['_v119e_result']['selected_occurrences'],2);self.assertNotIn('folder',env)
    def test_mask_pin(self):
        with patch('replay_selection.Mask',FakeMask),self.assertRaisesRegex(ValueError,'MASK_PIN'):instrument(SRC,'0'*64)
    def test_missing_output_boundary(self):
        src=SRC.replace('folder=1/0','other=1/0')
        with patch('replay_selection.Mask',FakeMask),self.assertRaisesRegex(ValueError,'OUTPUT_BOUNDARY'):instrument(src,pin(src))
    def test_reserved(self):
        src='_v119e_fake=1\n'+SRC
        with patch('replay_selection.Mask',FakeMask),self.assertRaisesRegex(ValueError,'RESERVED_NAME'):instrument(src,pin(src))
if __name__=='__main__':unittest.main()
