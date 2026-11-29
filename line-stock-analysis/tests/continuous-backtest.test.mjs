import test from 'node:test';
import assert from 'node:assert/strict';
import {replayContinuousBacktest} from '../continuous-backtest.mjs';
const dates=['2026-11-25','2026-11-26','2026-11-27','2026-11-30'],sha='a'.repeat(64);
const codes=['2317','2330'];
const sig=(date,code,side='buy')=>({date,market:'twse',code,side,shares:1000,afterCloseVerified:true,evidenceSha256:sha});
function fixture(){
 const sessions=dates.map((date,i)=>({date,verified:true,bars:new Map(codes.map(code=>{
  const p=100+i*5,price=String(p*10000);
  return ['twse:'+code,{date,market:'twse',code,verified:true,ordinaryStockVerified:true,currentListingVerified:true,
   completedSessionVerified:true,regularSessionVerified:true,corporateActionFreeVerified:true,priceLimitsVerified:true,
   suspended:false,evidenceSha256:sha,open:price,close:price,high:String((p+5)*10000),low:String((p-5)*10000),
   upperLimit:String((p+10)*10000),lowerLimit:String((p-10)*10000),volumeShares:100000}];
 }))}));
 return {sessions,calendar:{verified:true,sessions:dates},signals:[sig(dates[0],'2330'),sig(dates[1],'2330','sell')],
 initialCash:'2000000000',executionPolicy:{researchPolicyConfirmed:true,slippageBps:0,maxPriorVolumeParticipationBps:100,lotSize:1000},
 evidence:{pointInTimeVerified:true,corporateActionsAbsentVerified:true,historicalFeePolicyVerified:true,historicalTickPolicyVerified:true,frozenSignalRosterVerified:true,strategyConfigSha256:sha}};
}
test('continuous buy then sell uses next-session prices and reconciles net profits',()=>{
 const r=replayContinuousBacktest(fixture());
 assert.equal(r.status,'CONTINUOUS_RESEARCH_REPLAY');assert.equal(r.filledSignals,2);
 assert.equal(r.ledger.holdings.length,0);
 assert.equal(r.ledger.realizedNet,'43630000');assert.equal(r.ledger.cash,'2043630000');
 assert.equal(r.performance.points.length,4);
 assert.ok(Math.abs(r.performance.netTimeWeightedReturn-.021815)<1e-12);
 assert.equal(r.modelRelease,'BLOCKED');
});
test('simultaneous signals share cash and use deterministic prior-fixed priority',()=>{
 const x=fixture();x.initialCash='1100000000';x.signals=[sig(dates[0],'2330'),sig(dates[0],'2317')];
 const r=replayContinuousBacktest(x);
 assert.equal(r.status,'CONTINUOUS_RESEARCH_REPLAY');assert.equal(r.filledSignals,1);assert.equal(r.noFillSignals,1);
 assert.equal(r.ledger.holdings[0].code,'2317');assert.equal(r.executions[1].reason,'INSUFFICIENT_CASH_AT_EXECUTION');
 assert.deepEqual(replayContinuousBacktest({...x,signals:[...x.signals].reverse()}),r);
});
test('same-session sale proceeds cannot fund another opening buy',()=>{
 const x=fixture();x.initialCash='1100000000';x.signals.push(sig(dates[1],'2317'));
 const r=replayContinuousBacktest(x);
 assert.equal(r.status,'CONTINUOUS_RESEARCH_REPLAY');assert.equal(r.filledSignals,2);assert.equal(r.noFillSignals,1);
 assert.equal(r.executions.at(-1).reason,'INSUFFICIENT_CASH_AT_EXECUTION');assert.equal(r.ledger.holdings.length,0);
});
test('duplicate, final-day signal, missing source and missing held close block',()=>{
 const x=fixture();
 assert.equal(replayContinuousBacktest({...x,signals:[...x.signals,x.signals[0]]}).reason,'DUPLICATE_DAILY_INSTRUMENT_SIGNAL');
 assert.equal(replayContinuousBacktest({...x,signals:[sig(dates.at(-1),'2330')]}).reason,'SIGNAL_ROSTER_INVALID');
 assert.equal(replayContinuousBacktest({...x,evidence:{...x.evidence,historicalFeePolicyVerified:false}}).reason,'BACKTEST_EVIDENCE_UNVERIFIED');
 x.sessions[1].bars.get('twse:2330').completedSessionVerified=false;
 assert.equal(replayContinuousBacktest(x).reason,'HELD_POSITION_CLOSE_UNVERIFIED');
});
