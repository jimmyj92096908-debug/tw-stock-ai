import test from 'node:test';
import assert from 'node:assert/strict';
import {replayTrailingTransition} from '../trailing-profit.mjs';
const policy={activationNetBps:500,drawdownBps:800,atrMultiplierHundredths:300,breakEvenFloor:true};
const h={market:'twse',code:'2330',shares:1000,cost:'1000000'};
const dates=['2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-30'];
function epoch(holding,rows){
 const mapped=rows.map(([date,close,atr='5'])=>({date,close:String(close),atr14:String(atr),verified:true,ordinaryStockVerified:true}));
 return {holding,expectedTradeDate:mapped.at(-1).date,currentClose:mapped.at(-1).close,history:{...holding,epochStart:mapped[0].date,verified:true,sessionCoverageVerified:true,holdingEpochVerified:true,corporateActionFreeVerified:true,positionUnchangedVerified:true,rows:mapped}};
}
function example(kind='add'){
 const prior=epoch(h,[[dates[0],100],[dates[1],110],[dates[2],150]]);
 const next=kind==='add'?{...h,shares:2000,cost:'1225000'}:{...h,shares:500};
 const current=epoch(next,[[dates[3],145,30],[dates[4],146,30]]);
 const transition={market:h.market,code:h.code,kind,shares:kind==='add'?1000:500,fillPrice:'145',tradeDate:dates[3],previousCompletedSession:dates[2],nextCompletedSession:dates[3],verified:true,singleFillVerified:true,noInterveningSessionVerified:true,corporateActionFreeVerified:true,fillBeforeFirstCloseVerified:true,costBasisVerified:true};
 return {prior,current,transition,policy};
}
test('add inherits prior high and line even with higher cost and wider ATR',()=>{
 const r=replayTrailingTransition(example());
 assert.equal(r.status,'ACTIVE');assert.equal(r.highWater,'1500000');
 assert.equal(r.protectionLine,'1380000');assert.equal(r.priorProtectionLine,'1380000');
 assert.equal(r.activatedOn,dates[1]);assert.equal(r.tradeAuthorized,false);
});
test('partial reduction preserves line and later triggers',()=>{
 const x=example('reduce');
 x.current=epoch(x.current.holding,[[dates[3],145,30],[dates[4],138,30]]);
 const r=replayTrailingTransition(x);
 assert.equal(r.status,'TRIGGERED');assert.equal(r.triggeredOn,dates[4]);assert.equal(r.protectionLine,'1380000');
});
test('partial reduction cannot clear an earlier trigger; add after trigger blocked',()=>{
 for(const kind of ['reduce','add']){
  const x=example(kind);
  x.prior=epoch(h,[[dates[0],100],[dates[1],150],[dates[2],138]]);
  const r=replayTrailingTransition(x);
  if(kind==='reduce'){assert.equal(r.status,'TRIGGERED');assert.equal(r.triggeredOn,dates[2])}
  else assert.equal(r.reason,'ADD_AFTER_TRAILING_TRIGGER');
 }
});
test('changed costs, fill at line, gaps or actions are blocked',()=>{
 const x=example();
 for(const flag of ['verified','singleFillVerified','noInterveningSessionVerified','corporateActionFreeVerified','fillBeforeFirstCloseVerified','costBasisVerified'])
  assert.equal(replayTrailingTransition({...x,transition:{...x.transition,[flag]:false}}).status,'BLOCKED');
 assert.equal(replayTrailingTransition({...x,transition:{...x.transition,fillPrice:'138'}}).reason,'ADD_AT_OR_BELOW_PROTECTION_LINE');
 assert.equal(replayTrailingTransition({...x,transition:{...x.transition,fillPrice:'144'}}).reason,'TRANSITION_COST_OR_QUANTITY_MISMATCH');
 assert.equal(replayTrailingTransition({...x,transition:{...x.transition,shares:999}}).status,'BLOCKED');
 assert.equal(replayTrailingTransition({...x,transition:{...x.transition,tradeDate:dates[4]}}).status,'BLOCKED');
});
test('new high raises inherited line; no trigger reset',()=>{
 const x=example();
 x.current=epoch(x.current.holding,[[dates[3],145,30],[dates[4],160,4],[dates[5],147,4]]);
 const r=replayTrailingTransition(x);
 assert.equal(r.protectionLine,'1480000');assert.equal(r.status,'TRIGGERED');
});
