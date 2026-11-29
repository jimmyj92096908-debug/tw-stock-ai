import test from 'node:test';
import assert from 'node:assert/strict';
import {evaluatePosition} from '../portfolio-decision.mjs';
const day='2026-11-30',target={market:'twse',code:'2330'};
const holding={...target,shares:1000,cost:'1000000'};
const policy={ownerPolicyConfirmed:true,takeProfitMode:'fixed',stopLossBps:500,takeProfitBps:1500,maxPositionBps:3000,cashReserveBps:2000,minExpectedNetBps:200,maxIncrementalStressLossBps:100};
const signal={...target,tradeDate:day,verified:true,thesis:'valid',modelReleaseApproved:true,forecastApproved:true,marketRegime:'favorable',trendConfirmed:true,portfolioRiskPass:true,sectorRiskPass:true,expectedExitPrice:'120',stressExitPrice:'100'};
function input(close='110',extra={}){
 return {snapshot:{cash:'9000000000',holdings:[holding]},quotes:{verified:true,date:day,prices:new Map([['twse:2330',{date:day,ordinaryStockVerified:true,close}]])},expectedTradeDate:day,target,policy,signal,proposedAddShares:100,...extra};
}
const run=(close,extra)=>evaluatePosition(input(close,extra));
test('unconfirmed thresholds, missing cash, stale quote or unclassified instrument wait',()=>{
 assert.equal(run('110',{policy:{...policy,ownerPolicyConfirmed:false}}).reason,'POLICY_NOT_CONFIRMED');
 assert.equal(run('110',{snapshot:{cash:null,holdings:[holding]}}).reason,'CASH_UNKNOWN');
 assert.equal(run('110',{quotes:{...input().quotes,date:'2026-11-27'}}).reason,'SESSION_UNVERIFIED');
 assert.equal(run('110',{quotes:{...input().quotes,prices:new Map()}}).reason,'INCOMPLETE_VERIFIED_VALUATION');
});
test('net stop loss first even if add signal or overexposure',()=>{
 const r=run('95',{policy:{...policy,maxPositionBps:500}});
 assert.equal(r.action,'STOP_LOSS_REVIEW');assert.equal(r.reason,'NET_LOSS_LIMIT');
 assert.equal(r.tradeAuthorized,false);
 assert.equal(run('110',{signal:{...signal,thesis:'invalid'}}).reason,'VERIFIED_THESIS_INVALID');
});
test('risk reduction before take profit; profit before adding',()=>{
 assert.equal(run('120',{policy:{...policy,maxPositionBps:1000}}).action,'TRIM_REVIEW');
 assert.equal(run('120').action,'TAKE_PROFIT_REVIEW');
 assert.equal(run('110',{snapshot:{cash:'100000000',holdings:[holding]},policy:{...policy,maxPositionBps:8000,cashReserveBps:2000}}).action,'TRIM_REVIEW');
});
test('no chasing with unapproved model, net loss, bad signal or absent size',()=>{
 assert.equal(run('110',{signal:{...signal,modelReleaseApproved:false}}).action,'HOLD_REVIEW');
 assert.equal(run('100').reason,'ADD_BLOCKED_NET_LOSS');
 assert.equal(run('110',{signal:{...signal,tradeDate:'2026-11-27'}}).action,'WAIT');
 assert.equal(run('110',{proposedAddShares:undefined}).reason,'ADD_SIZE_NOT_PROVIDED_OR_INVALID');
});
test('post-add cash, concentration, net edge and stress limits block',()=>{
 assert.equal(run('110',{proposedAddShares:999999}).reason,'ADD_CASH_LIMIT');
 assert.equal(run('110',{proposedAddShares:2000}).reason,'ADD_POSITION_CAP');
 assert.equal(run('110',{signal:{...signal,expectedExitPrice:'110.1'}}).reason,'ADD_NET_EDGE_INSUFFICIENT');
 assert.equal(run('110',{signal:{...signal,stressExitPrice:'1'},policy:{...policy,maxIncrementalStressLossBps:1}}).reason,'ADD_STRESS_BUDGET_EXCEEDED');
});
test('fully hypothetical approved scenario outputs one research candidate only',()=>{
 const r=run('110');
 assert.equal(r.action,'ADD_REVIEW');assert.equal(r.proposedAddShares,100);
 assert.equal(r.tradeAuthorized,false);assert.equal(r.researchOnly,true);
 assert.equal(BigInt(r.estimatedEntryCash),110160000n);
 assert.equal(BigInt(r.postCash),8889840000n);
});
