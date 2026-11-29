import test from 'node:test';
import assert from 'node:assert/strict';
import {stockTick2026,stockBreakEven2026,roundTrip} from '../kgi-trade-cost.mjs';
import {portfolioReport} from '../private-portfolio.mjs';
test('ordinary stock tick thresholds and exact break even',()=>{
 for(const [p,t] of [[99999n,100n],[100000n,500n],[500000n,1000n],[1000000n,5000n],[5000000n,10000n],[10000000n,50000n]])assert.equal(stockTick2026(p),t);
 for(const [buyPrice,shares] of [[1000000n,1000],[10000n,1],[99900n,1],[499500n,999],[999000n,1001],[4995000n,2000],[9990000n,1],[12000000n,1000]]){
  const p=stockBreakEven2026(buyPrice,shares);
  assert.equal(p%stockTick2026(p),0n);
  assert.ok(roundTrip({buyPrice,sellPrice:p,shares}).netProfit>=0n);
  assert.ok(roundTrip({buyPrice,sellPrice:p-stockTick2026(p-1n),shares}).netProfit<0n);
 }
 assert.equal(stockBreakEven2026(1000000n,1000),1010000n);
 assert.equal(stockBreakEven2026(10000n,1),40000n);
 assert.equal(stockBreakEven2026(1000000000000n,1000),null);
});
test('brute force tiny positions matches lower-bound search',()=>{
 for(const buyPrice of [100n,10000n,99900n])for(const shares of [1,2,3,99]){
  let p=100n;
  while(roundTrip({buyPrice,sellPrice:p,shares}).netProfit<0n)p+=stockTick2026(p);
  assert.equal(stockBreakEven2026(buyPrice,shares),p);
 }
});
test('portfolio fixed full fee, signed return, missing and future grid gate',()=>{
 const s={cash:'0',holdings:[{market:'twse',code:'2330',shares:1000,cost:'1000000'}]};
 const q={date:'2026-11-30',prices:new Map([['twse:2330',{date:'2026-11-30',close:'100'}]])};
 const msg=portfolioReport(s,q,{discountBps:100});
 assert.match(msg,/不打折/);assert.match(msg,/估計淨損益 NT\$-586.00/);
 assert.match(msg,/兩平參考 101.00/);assert.match(msg,/淨報酬率 -0.59%/);
 assert.match(msg,/虧損持股 1/);
 assert.doesNotMatch(portfolioReport(s,{...q,prices:new Map()}),/估計淨損益/);
 assert.match(portfolioReport(s,{date:'2027-07-05',prices:new Map([['twse:2330',{date:'2027-07-05',close:'100'}]])}),/兩平參考 尚無/);
});
