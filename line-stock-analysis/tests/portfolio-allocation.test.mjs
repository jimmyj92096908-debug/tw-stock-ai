import test from 'node:test';
import assert from 'node:assert/strict';
import {comparePortfolioAllocations} from '../portfolio-allocation.mjs';
const day='2026-11-30',start='2026-11-27';
const riskPolicy={ownerPolicyConfirmed:true,recoveryBps:100,warningBps:300,defensiveBps:600,normalStockCapBps:7000,warningStockCapBps:5000,defensiveStockCapBps:2500,singleStockCapBps:4000,sectorCapBps:5000};
function setup(){
 const dates=Array.from({length:60},(_,i)=>new Date(Date.parse(day+'T00:00:00Z')-(59-i)*86400000).toISOString().slice(0,10));
 const asset=(code,sector,fn)=>({market:'twse',code,sector,ordinaryStockVerified:true,currentListingVerified:true,classificationVerified:true,classificationDate:day,returns:dates.map((_,i)=>fn(i))});
 const riskInput={expectedTradeDate:day,policy:riskPolicy,sectorEvidence:new Map(),performanceInput:{
 mode:'paper',events:[{seq:1,id:'d',date:start,kind:'deposit',amount:'10000000000'}],
 sessions:[start,day].map(date=>({date,verified:true,prices:new Map()})),expectedSessions:[start,day],coverageVerified:true,corporateActionsAbsentVerified:true,calendarCoverageVerified:true,flowTimingVerified:true}};
 return {riskInput,history:{verified:true,calendarCoverageVerified:true,totalReturnBasisVerified:true,pointInTimeVerified:true,dates,assets:[
 asset('2330','semi',i=>.02*Math.sin(i)),asset('2454','semi',i=>.018*Math.sin(i)+.003*Math.cos(i)),asset('2317','electronics',i=>.008*Math.cos(i*1.3))]},
 allocationPolicy:{ownerPolicyConfirmed:true,requestedStockBps:7000,singleStockCapBps:4000,sectorCapBps:5000}};
}
test('three deterministic candidates respect caps and preserve cash',()=>{
 const x=setup(),r=comparePortfolioAllocations(x);
 assert.equal(r.status,'ALLOCATION_RESEARCH');assert.equal(r.candidates.length,4);
 for(const {result:w} of r.candidates){
  assert.ok(w);assert.equal(w.stockBps+w.cashBps,10000);assert.ok(w.stockBps<=7000);
  assert.ok(w.weights.every(a=>a.weightBps<=4000));assert.ok(Object.values(w.sectorBps).every(v=>v<=5000));
  assert.ok(Number.isFinite(w.annualVolatility));
 }
 assert.equal(r.tradeAuthorized,false);assert.equal(r.rebalanceAuthorized,false);
 const rev={...x,history:{...x.history,assets:[...x.history.assets].reverse()}};
 assert.deepEqual(comparePortfolioAllocations(rev),r);
 const inv=r.candidates[1].result.weights;
 assert.ok(inv.find(a=>a.code==='2317').weightBps>inv.find(a=>a.code==='2330').weightBps);
});
test('target volatility only reduces exposure and retains cash',()=>{
 const x=setup(),base=comparePortfolioAllocations(x),r=comparePortfolioAllocations({...x,allocationPolicy:{...x.allocationPolicy,annualVolTargetBps:300}});
 for(let i=0;i<4;i++){
  const w=r.candidates[i].result;assert.ok(w);assert.ok(w.annualVolatility<=.03+1e-12);assert.ok(w.stockBps<=base.candidates[i].result.stockBps);
 }
});
test('identical correlated returns and singular covariance are supported',()=>{
 const x=setup(),a=x.history.assets[0].returns;
 x.history.assets=x.history.assets.map(h=>({...h,returns:a}));
 const r=comparePortfolioAllocations(x);
 assert.equal(r.status,'ALLOCATION_RESEARCH');assert.ok(r.candidates.slice(0,3).every(c=>c.result!==null));assert.equal(r.candidates[3].result,null);
});
test('stale, missing, zero variance, duplicate and unapproved policy block',()=>{
 const x=setup(),p=x.allocationPolicy,h=x.history;
 for(const [patch,reason] of [
 [{allocationPolicy:{...p,ownerPolicyConfirmed:false}},'ALLOCATION_POLICY_NOT_CONFIRMED'],
 [{allocationPolicy:{...p,singleStockCapBps:4500}},'ALLOCATION_LIMIT_EXCEEDS_RISK_POLICY'],
 [{history:{...h,pointInTimeVerified:false}},'ALLOCATION_HISTORY_UNVERIFIED'],
 [{history:{...h,dates:h.dates.slice(1)}},'ALLOCATION_HISTORY_UNVERIFIED'],
 [{history:{...h,assets:[h.assets[0],h.assets[0]]}},'ALLOCATION_ASSET_UNVERIFIED'],
 [{history:{...h,assets:h.assets.map(a=>({...a,returns:a.returns.map(()=>0)}))}},'ALLOCATION_DEGENERATE_VARIANCE'],
 [{history:{...h,assets:h.assets.map(a=>({...a,currentListingVerified:false}))}},'ALLOCATION_ASSET_UNVERIFIED']
 ])assert.equal(comparePortfolioAllocations({...x,...patch}).reason,reason);
});
