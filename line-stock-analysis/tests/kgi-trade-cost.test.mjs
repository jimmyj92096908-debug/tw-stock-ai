import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {tradeCost,roundTrip} from '../kgi-trade-cost.mjs';
import {portfolioReport} from '../private-portfolio.mjs';
test('shared Python and JS exact fee vectors',async()=>{
 const rows=JSON.parse(await readFile(new URL('../../tests/fixtures/kgi_trade_cost_vectors.json',import.meta.url),'utf8'));
 for(const v of rows){
  const r=tradeCost({price:BigInt(v.price),shares:v.shares,side:v.side,product:v.product,discountBps:v.discount_bps,tradeDate:v.trade_date,dayTradeVerified:v.day_trade_verified});
  for(const k of ['fee','tax','cash'])assert.equal(r[k],BigInt(v[k]));
 }
});
test('round trip and unverified tax status',()=>{
 const r=roundTrip({buyPrice:1000000n,sellPrice:1100000n,shares:1000});
 assert.equal(r.netProfit,93690000n);assert.equal(r.totalCosts,6310000n);
 for(const opts of [{product:'bond_etf'},{discountBps:0},{product:'stock_daytrade',tradeDate:'2027-12-31'},{product:'stock_daytrade',tradeDate:'2028-01-01',dayTradeVerified:true},{product:'stock_daytrade',tradeDate:'2027-02-30',dayTradeVerified:true}]){
  assert.throws(()=>tradeCost({price:1000000n,shares:1000,side:'sell',...opts}));
 }
});
test('portfolio shows net estimate separately from gross and never double charges cash',()=>{
 const s={cash:'5000000000',holdings:[{market:'twse',code:'2330',shares:1000,cost:'1000000'}]};
 const q={date:'2026-11-19',prices:new Map([['twse:2330',{date:'2026-11-19',close:'110'}]])};
 const msg=portfolioReport(s,q);
 assert.match(msg,/總資產 NT\$610,000.00/);
 assert.match(msg,/估計扣費淨損益 NT\$9,369.00/);
 assert.match(msg,/估計賣出證交稅 NT\$330.00/);
 assert.doesNotMatch(portfolioReport(s,{...q,prices:new Map()}),/估計扣費淨損益/);
});
