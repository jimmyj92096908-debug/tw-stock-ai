"""V119E research-only selection capture; no order or price inference."""
import hashlib
import json
import math
from collections import defaultdict
import numpy as np

class Capture:
    def __init__(self, days=None):
        self.keys = defaultdict(list)
        self.days = None if days is None else set(days)
        self.pending = {}
        self.active = False
        self.windows = 0
        self.selected = 0
        self.missing = 0
        self.digest = hashlib.sha256()
    def key(self, market, stock, day, labels):
        if self.days is not None and day not in self.days: return
        if market not in ('twse','tpex') or not isinstance(stock,str) or not stock or stock in ('1589','1808'):
            raise ValueError('KEY_SCOPE')
        self.keys[day].append((market,stock,tuple(float(v) for v in labels)))
    def begin(self, day, horizon, model, cadence, y, markets):
        if self.active or self.pending:
            raise ValueError('UNCONSUMED_WINDOW')
        self.day,self.horizon,self.model,self.cadence = day,horizon,model,cadence
        self.rows = self.keys[day]
        if len(self.rows)!=len(y) or len(y)!=len(markets) or len({(m,s) for m,s,_ in self.rows})!=len(y):
            raise ValueError('KEY_ALIGNMENT')
        col = (5,20).index(horizon)
        expected = np.asarray([z[2][col] for z in self.rows],dtype=y.dtype)
        if not np.array_equal(expected,y,equal_nan=True) or not np.array_equal([0 if z[0]=='twse' else 1 for z in self.rows],markets):
            raise ValueError('LABEL_MARKET_ALIGNMENT')
        self.active=True
    def select(self, market, indices, y):
        if not self.active: return  # original synthetic evaluation safety test
        if market in self.pending: raise ValueError('DUPLICATE_MARKET')
        rows=[]
        for i in indices:
            i=int(i)
            if not 0<=i<len(self.rows): raise ValueError('INDEX_SCOPE')
            m,s,_=self.rows[i]
            if m!=market: raise ValueError('MARKET_ALIGNMENT')
            v=float(y[i]); rows.append((i,s,v if math.isfinite(v) else None))
        if len({r[0] for r in rows})!=len(rows): raise ValueError('DUPLICATE_SELECTION')
        self.pending[market]=rows
    def window(self, record):
        m=record['market']; rows=self.pending.pop(m,[])
        n=len(rows); missing=sum(v is None for _,_,v in rows)
        if not self.active or n!=record['selected_rows'] or missing!=record['selected_missing']:
            raise ValueError('SELECTION_COUNTS')
        mean=float(np.mean([v for _,_,v in rows])) if n and not missing else None
        ref=record['selected_mean']
        if (mean is None)!=(ref is None) or (mean is not None and not math.isclose(mean,ref,rel_tol=1e-6,abs_tol=1e-9)):
            raise ValueError('SELECTION_MEAN')
        payload=[self.day,self.horizon,self.model,self.cadence,m,rows]
        self.digest.update(json.dumps(payload,separators=(',',':'),allow_nan=False).encode()+b'\n')
        self.windows+=1;self.selected+=n;self.missing+=missing
    def end(self):
        if self.pending: raise ValueError('UNCONSUMED_SELECTION')
        self.active=False
    def finish(self, fits, records, summaries, parent):
        if self.active or self.pending or self.windows!=len(records): raise ValueError('WINDOW_CONSERVATION')
        if fits!=parent['fits'] or records!=parent['window_records'] or summaries!=parent['summaries']:
            raise ValueError('PARENT_REPLAY_MISMATCH')
        if self.selected!=sum(r['selected_rows'] for r in records) or self.missing!=sum(r['selected_missing'] for r in records):
            raise ValueError('DENOMINATOR')
        return dict(status='V119E_SELECTION_REPLAY_PASS', windows=self.windows, selected_occurrences=self.selected, missing_occurrences=self.missing, selection_sha256=self.digest.hexdigest(), parent_fit_window_summary_exact=True, raw_selected_rows_persisted=False, historical_price_path_verified=False, approved_execution_labels=0, cost_reprice_status='BLOCKED', model_release='BLOCKED', trade_authorized=False)
