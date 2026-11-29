import test from 'node:test';
import assert from 'node:assert/strict';
import {simulateNextSession} from '../next-session-execution.mjs';
const d='2026-11-27',next='2026-11-30',id={market:'twse',code:'2330'},hash='a'.repeat(64);
const source={...id,verified:true,ordinaryStockVerified:true,currentListingVerified:true,evidenceSha256:hash};
function input(side='buy'){
 return {signal:{...id,date:d,side,shares:2000,afterCloseVerified:true,evidenceSha256:hash},
 calendar:{verified:true,sessions:[d,next]},
 prior:{...source,date:d,completedSessionVerified:true,volumeShares:100000},
 bar:{...source,date:next,regularSessionVerified:true,corporateActionFreeVerified:true,priceLimitsVerified:true,suspended:false,
 open:'1100000',high:'1150000',low:'1050000',close:'1120000',upperLimit:'1200000',lowerLimit:'1000000',volumeShares:50000},
 policy:{researchPolicyConfirmed:true,slippageBps:30,maxPriorVolumeParticipationBps:100,lotSize:1000},
 account:{verified:true,date:d,cash:'10000000000',availableShares:2000}};
}
test('next-session open with adverse tick rounding and prior volume cap',()=>{
 const r=simulateNextSession(input());
 assert.equal(r.status,'FILL_SCENARIO');assert.equal(r.executionDate,next);
 assert.equal(r.scenarioShares,1000);assert.equal(r.unfilledShares,1000);
 assert.equal(r.scenarioPrice,'1105000');assert.equal(r.fee,'1580000');
 assert.equal(r.tax,'0');assert.equal(r.cashAfter,'8893420000');
 assert.equal(r.slippageCost,'5000000');assert.equal(r.actualExecutionVerified,false);
});
test('sell with adverse rounding, fee and tax',()=>{
 const r=simulateNextSession(input('sell'));
 assert.equal(r.status,'FILL_SCENARIO');assert.equal(r.scenarioPrice,'1095000');
 assert.equal(r.fee,'1570000');assert.equal(r.tax,'3290000');
 assert.equal(r.cashAfter,'11090140000');assert.equal(r.sharesAfter,1000);
});
test('no same-day or skipped-session fills; unverified evidence blocked',()=>{
 const x=input();
 for(const patch of [
 {bar:{...x.bar,date:d}},
 {bar:{...x.bar,date:'2026-12-01'}},
 {prior:{...x.prior,completedSessionVerified:false}},
 {signal:{...x.signal,afterCloseVerified:false}},
 {bar:{...x.bar,corporateActionFreeVerified:false}},
 {policy:{...x.policy,lotSize:1}},
 {calendar:{...x.calendar,verified:false}}
 ])assert.equal(simulateNextSession({...x,...patch}).status,'BLOCKED');
});
test('suspension, limit queue, zero volume and unsupported fill do not execute',()=>{
 const x=input();
 for(const [patch,reason] of [
 [{bar:{...x.bar,suspended:true}},'SUSPENDED'],
 [{bar:{...x.bar,open:'1200000',high:'1200000'}},'ADVERSE_LIMIT_AT_OPEN'],
 [{bar:{...x.bar,volumeShares:0}},'ZERO_VOLUME'],
 [{bar:{...x.bar,volumeShares:999}},'DAILY_BAR_CANNOT_SUPPORT_SCENARIO'],
 [{bar:{...x.bar,high:'1100000',close:'1100000'}},'DAILY_BAR_CANNOT_SUPPORT_SCENARIO'],
 [{prior:{...x.prior,volumeShares:99999}},'PRIOR_VOLUME_CAP'],
 [{account:{...x.account,cash:'1'}},'INSUFFICIENT_CASH_AT_EXECUTION']
 ])assert.equal(simulateNextSession({...x,...patch}).reason,reason);
});
test('future daily volume does not increase planned quantity; oversell blocked',()=>{
 const x=input(),a=simulateNextSession(x),b=simulateNextSession({...x,bar:{...x.bar,volumeShares:900000}});
 assert.equal(a.scenarioShares,b.scenarioShares);
 const s=input('sell');
 assert.equal(simulateNextSession({...s,account:{...s.account,availableShares:1000}}).reason,'SELL_EXCEEDS_POSITION');
});
