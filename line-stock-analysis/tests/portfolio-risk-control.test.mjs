import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewPortfolioRisk,evaluateRiskControlledPosition} from '../portfolio-risk-control.mjs';
const dates=['2026-11-24','2026-11-25','2026-11-26','2026-11-27','2026-11-30'];
const stock={market:'twse',code:'2330',ordinaryStockVerified:true},other={market:'twse',code:'2317',ordinaryStockVerified:true};
const events=[{seq:1,id:'d',date:dates[0],kind:'deposit',amount:'10000000000'},
 {...stock,seq:2,id:'b',date:dates[0],kind:'buy',shares:4000,price:'1000000'},
 {...other,seq:3,id:'b2',date:dates[0],kind:'buy',shares:1000,price:'1000000'}];
const policy={ownerPolicyConfirmed:true,recoveryBps:100,warningBps:300,defensiveBps:600,
 normalStockCapBps:7000,warningStockCapBps:5000,defensiveStockCapBps:2500,singleStockCapBps:5000,sectorCapBps:6000};
function input(prices=[100,120,80,100,110]){
 const sessions=dates.map((date,i)=>({date,verified:true,prices:new Map([
 ['twse:2330',{date,price:String(prices[i]*10000),ordinaryStockVerified:true}],
 ['twse:2317',{date,price:'1000000',ordinaryStockVerified:true}]])}));
 return {expectedTradeDate:dates.at(-1),policy,sectorEvidence:new Map([
 ['twse:2330',{date:dates.at(-1),verified:true,sector:'semiconductor'}],
 ['twse:2317',{date:dates.at(-1),verified:true,sector:'electronics'}]]),
 performanceInput:{mode:'paper',events,sessions,expectedSessions:dates,coverageVerified:true,corporateActionsAbsentVerified:true,calendarCoverageVerified:true,flowTimingVerified:true}};
}
test('defensive state persists until recovery threshold; blocks additions',()=>{
 const a=reviewPortfolioRisk(input());
 assert.equal(a.status,'RISK_REVIEW');assert.equal(a.tier,'DEFENSIVE');
 assert.equal(a.addPermittedByCurrentRisk,false);assert.ok(a.before.violations.includes('TOTAL_STOCK_CAP'));
 const b=reviewPortfolioRisk(input([100,120,80,100,120]));
 assert.equal(b.tier,'NORMAL');assert.equal(b.addPermittedByCurrentRisk,true);
});
test('sell-only scenario includes full fees, cash and remaining exposure',()=>{
 const a=reviewPortfolioRisk({...input(),reductions:[{...stock,shares:3000}]});
 assert.equal(a.scenario.status,'ALL_LIMITS_MET');
 assert.equal(a.scenario.estimatedFee,'4710000');assert.equal(a.scenario.estimatedTax,'9900000');
 assert.equal(BigInt(a.before.grossAssets)-BigInt(a.scenario.after.grossAssets),BigInt(a.scenario.estimatedCosts));
 assert.ok(a.scenario.after.stockWeight<=.25);assert.equal(a.tradeAuthorized,false);
 const b=reviewPortfolioRisk({...input(),reductions:[{...stock,shares:100}]});
 assert.equal(b.scenario.status,'LIMITS_STILL_EXCEEDED');
});
test('reject invalid, duplicate or oversold proposals',()=>{
 for(const reductions of [[{...stock,shares:4001}],[{...stock,shares:100},{...stock,shares:100}],[{...stock,shares:-1}],[]])
  assert.equal(reviewPortfolioRisk({...input(),reductions}).scenario.status,'BLOCKED');
});
test('unconfirmed policy, stale classification or missing quote block',()=>{
 const a=input();
 assert.equal(reviewPortfolioRisk({...a,policy:{...policy,ownerPolicyConfirmed:false}}).reason,'RISK_POLICY_NOT_CONFIRMED');
 assert.equal(reviewPortfolioRisk({...a,sectorEvidence:new Map()}).reason,'SECTOR_CLASSIFICATION_UNVERIFIED');
 assert.equal(reviewPortfolioRisk({...a,expectedTradeDate:'2026-11-27'}).reason,'RISK_INPUT_UNVERIFIED');
 assert.equal(reviewPortfolioRisk({...a,performanceInput:{...a.performanceInput,calendarCoverageVerified:false}}).reason,'PERFORMANCE_BLOCKED');
});
const positionPolicy={ownerPolicyConfirmed:true,takeProfitMode:'fixed',stopLossBps:500,takeProfitBps:3000,maxPositionBps:6000,cashReserveBps:1000,minExpectedNetBps:200,maxIncrementalStressLossBps:200};
const signal={...stock,tradeDate:dates.at(-1),verified:true,thesis:'valid',modelReleaseApproved:true,forecastApproved:true,marketRegime:'favorable',trendConfirmed:true,portfolioRiskPass:true,sectorRiskPass:true,expectedExitPrice:'140',stressExitPrice:'105'};
test('aggregate risk wrapper overrides add approval and preserves stop loss',()=>{
 const a=evaluateRiskControlledPosition({riskInput:input(),target:stock,positionPolicy,signal,proposedAddShares:100});
 assert.equal(a.reason,'PORTFOLIO_RISK_BLOCKS_ADD');
 const b=evaluateRiskControlledPosition({riskInput:input([100,120,80,100,90]),target:stock,positionPolicy,signal,proposedAddShares:100});
 assert.equal(b.action,'STOP_LOSS_REVIEW');assert.equal(b.tradeAuthorized,false);
});
test('normal state still checks post-add portfolio constraints',()=>{
 const a=input([100,102,105,108,110]);
 const run=riskInput=>evaluateRiskControlledPosition({riskInput,target:stock,positionPolicy,signal,proposedAddShares:100});
 assert.equal(run(a).action,'ADD_REVIEW');
 const b=run({...a,policy:{...policy,singleStockCapBps:4250}});
 assert.equal(b.reason,'POST_ADD_PORTFOLIO_LIMIT');assert.ok(b.postAddViolations.includes('STOCK:twse:2330'));
});
