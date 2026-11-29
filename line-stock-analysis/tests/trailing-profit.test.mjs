import test from 'node:test';
import assert from 'node:assert/strict';
import {replayTrailing} from '../trailing-profit.mjs';
import {evaluatePosition} from '../portfolio-decision.mjs';
const holding={market:'twse',code:'2330',shares:1000,cost:'1000000'};
const policy={activationNetBps:500,drawdownBps:800,atrMultiplierHundredths:300,breakEvenFloor:true};
const dates=['2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-30'];
function input(prices,extras={}){
 const rows=prices.map((close,i)=>({date:dates[i],close:String(close),atr14:'5',verified:true,ordinaryStockVerified:true,...extras[i]}));
 return {holding,policy,expectedTradeDate:rows.at(-1).date,currentClose:rows.at(-1).close,history:{
 ...holding,epochStart:rows[0].date,verified:true,sessionCoverageVerified:true,holdingEpochVerified:true,corporateActionFreeVerified:true,positionUnchangedVerified:true,rows}};
}
test('activation uses net fees and not raw percentage',()=>{
 assert.equal(replayTrailing(input([100,105])).status,'INACTIVE');
 const a=replayTrailing(input([100,106]));
 assert.equal(a.status,'ACTIVE');assert.equal(a.activatedOn,dates[1]);assert.equal(a.protectionLine,'1010000');
});
test('ratchet never falls when ATR expands; trigger remains sticky',()=>{
 const a=replayTrailing(input([100,110,150]));
 assert.equal(a.protectionLine,'1380000');
 const b=replayTrailing(input([100,110,150,145],{3:{atr14:'30'}}));
 assert.equal(b.protectionLine,a.protectionLine);assert.equal(b.status,'ACTIVE');
 const c=replayTrailing(input([100,110,150,145,138,160],{3:{atr14:'30'}}));
 assert.equal(c.status,'TRIGGERED');assert.equal(c.triggeredOn,dates[4]);assert.equal(c.protectionLine,'1380000');
});
test('verified SMC reversal after activation, no unverified structure',()=>{
 assert.equal(replayTrailing(input([100,110,112],{2:{bearishStructureBreak:true}})).status,'ACTIVE');
 assert.equal(replayTrailing(input([100,110,112],{2:{bearishStructureBreak:true,structureVerified:true}})).reason,'VERIFIED_SMC_REVERSAL');
});
test('reject incomplete session history, changed position, actions, stale quote or invalid ATR',()=>{
 const a=input([100,110]);
 for(const flag of ['sessionCoverageVerified','holdingEpochVerified','corporateActionFreeVerified','positionUnchangedVerified'])
  assert.equal(replayTrailing({...a,history:{...a.history,[flag]:false}}).status,'BLOCKED');
 assert.equal(replayTrailing({...a,holding:{...holding,shares:2000}}).status,'BLOCKED');
 assert.equal(replayTrailing({...a,currentClose:'120'}).status,'BLOCKED');
 assert.equal(replayTrailing(input([100,110],{1:{atr14:null}})).status,'BLOCKED');
 assert.equal(replayTrailing({...a,expectedTradeDate:'2026-11-30'}).status,'BLOCKED');
});
test('trailing mode does not sell solely at fixed target and blocks unsafe add',()=>{
 const a=input([100,110,150]);
 const p={ownerPolicyConfirmed:true,takeProfitMode:'trailing',trailing:policy,stopLossBps:500,maxPositionBps:3000,cashReserveBps:2000,minExpectedNetBps:200,maxIncrementalStressLossBps:100};
 const make=x=>({snapshot:{cash:'9000000000',holdings:[holding]},quotes:{verified:true,date:x.expectedTradeDate,prices:new Map([['twse:2330',{date:x.expectedTradeDate,close:x.currentClose,ordinaryStockVerified:true}]])},expectedTradeDate:x.expectedTradeDate,target:holding,policy:p,trailingHistory:x.history,proposedAddShares:100});
 const active=evaluatePosition(make(a));
 assert.equal(active.reason,'ACTIVE_TRAIL_ADD_REBASE_UNVERIFIED');
 const b=evaluatePosition(make(input([100,110,150,138])));
 assert.equal(b.action,'TAKE_PROFIT_REVIEW');assert.equal(b.tradeAuthorized,false);
 assert.equal(evaluatePosition({...make(a),trailingHistory:undefined}).action,'WAIT');
 assert.equal(evaluatePosition(make(input([100,110,90]))).action,'STOP_LOSS_REVIEW');
 assert.equal(evaluatePosition({...make(a),policy:{...p,takeProfitMode:undefined}}).reason,'POLICY_NOT_CONFIRMED');
});
