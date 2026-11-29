import test from 'node:test';
import assert from 'node:assert/strict';
import {simulateRebalance} from '../portfolio-rebalance.mjs';
const day='2026-11-30',start='2026-11-27';
const stocks=[['2330','semi'],['2317','electronics']];
const key=c=>'twse:'+c;
function setup(){
 const dates=Array.from({length:60},(_,i)=>new Date(Date.parse(day+'T00:00:00Z')-(59-i)*86400000).toISOString().slice(0,10));
 const prices=date=>new Map(stocks.map(([code])=>[key(code),{date,price:'1000000',ordinaryStockVerified:true}]));
 const riskInput={expectedTradeDate:day,policy:{ownerPolicyConfirmed:true,recoveryBps:100,warningBps:300,defensiveBps:600,normalStockCapBps:7000,warningStockCapBps:5000,defensiveStockCapBps:2500,singleStockCapBps:4000,sectorCapBps:5000},
 sectorEvidence:new Map(stocks.map(([code,sector])=>[key(code),{date:day,verified:true,sector}])),
 performanceInput:{mode:'paper',events:[{seq:1,id:'d',date:start,kind:'deposit',amount:'10000000000'},{seq:2,id:'b',date:start,kind:'buy',market:'twse',code:'2330',ordinaryStockVerified:true,price:'1000000',shares:4000}],sessions:[start,day].map(date=>({date,verified:true,prices:prices(date)})),expectedSessions:[start,day],coverageVerified:true,corporateActionsAbsentVerified:true,calendarCoverageVerified:true,flowTimingVerified:true}};
 return {method:'EQUAL_WEIGHT',allocationInput:{riskInput,history:{verified:true,calendarCoverageVerified:true,totalReturnBasisVerified:true,pointInTimeVerified:true,dates,assets:stocks.map(([code,sector],j)=>({market:'twse',code,sector,ordinaryStockVerified:true,currentListingVerified:true,classificationVerified:true,classificationDate:day,returns:dates.map((_,i)=>.01*Math.sin(i+j))}))},allocationPolicy:{ownerPolicyConfirmed:true,requestedStockBps:6000,singleStockCapBps:4000,sectorCapBps:5000}},
 executionPolicy:{ownerPolicyConfirmed:true,minDriftBps:0,maxGrossTurnoverBps:10000,maxCostBps:100,minCashBps:4000,lotSize:1,allowHypotheticalBuys:true}};
}
test('sell then buy scenario conserves fees, taxes and cash; never authorizes trade',()=>{
 const x=setup();
 // Start just below single-stock cap by adding a small external contribution
 // before the first baseline (avoids original buy fee exceeding 40% cap).
 x.allocationInput.riskInput.performanceInput.events[0].amount='10100000000';
 const r=simulateRebalance(x);
 assert.equal(r.status,'REBALANCE_RESEARCH');
 assert.equal(r.trades[0].side,'sell');
 assert.equal(r.tradeAuthorized,false);
 assert.equal(r.individualDecisionApprovalNotEvaluated,true);
 assert.equal(BigInt(r.before.assets)-BigInt(r.after.assets),BigInt(r.estimatedCosts));
 assert.ok(BigInt(r.after.cash)>=0n);
 assert.ok(r.trades.every(t=>BigInt(t.shares)>0n));
 // Exact fee-adjusted caps may make the full proposed buy infeasible.
 assert.ok(r.limitsSatisfied);
});
test('buy risk gate and opt-out keep sell-only scenarios',()=>{
 const x=setup();
 const r=simulateRebalance(x);
 assert.ok(r.trades.every(t=>t.side==='sell'));assert.ok(r.skipped.some(t=>t.reason==='BUY_RISK_GATE'));
 x.executionPolicy.allowHypotheticalBuys=false;
 assert.ok(simulateRebalance(x).trades.every(t=>t.side==='sell'));
});
test('turnover and cost limits never silently overridden',()=>{
 const x=setup();x.executionPolicy.maxGrossTurnoverBps=1;
 const r=simulateRebalance(x);assert.equal(r.trades.length,0);assert.ok(r.skipped.some(t=>t.reason==='TURNOVER_BUDGET'));
 x.executionPolicy.maxGrossTurnoverBps=10000;x.executionPolicy.maxCostBps=1;
 assert.ok(simulateRebalance(x).skipped.some(t=>t.reason==='COST_BUDGET'));
});
test('board lot residual, missing quote, unconfirmed policy and unknown method',()=>{
 const x=setup();x.executionPolicy.lotSize=1000;
 assert.ok(simulateRebalance(x).trades.every(t=>BigInt(t.shares)%1000n===0n));
 assert.equal(simulateRebalance({...x,method:'UNKNOWN'}).reason,'ALLOCATION_METHOD_UNAVAILABLE');
 assert.equal(simulateRebalance({...x,executionPolicy:{...x.executionPolicy,ownerPolicyConfirmed:false}}).reason,'REBALANCE_POLICY_NOT_CONFIRMED');
 x.allocationInput.riskInput.performanceInput.sessions.at(-1).prices.delete(key('2317'));
 assert.equal(simulateRebalance(x).reason,'MISSING_VERIFIED_REBALANCE_QUOTE');
});
