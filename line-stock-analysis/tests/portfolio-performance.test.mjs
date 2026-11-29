import test from 'node:test';
import assert from 'node:assert/strict';
import {buildPortfolioPerformance} from '../portfolio-performance.mjs';
const dates=['2026-11-25','2026-11-26','2026-11-27','2026-11-30','2026-12-01'];
const stock={market:'twse',code:'2330',ordinaryStockVerified:true};
const deposit={seq:1,id:'d',date:dates[0],kind:'deposit',amount:'10000000000'};
const buy={...stock,seq:2,id:'b',date:dates[0],kind:'buy',shares:1000,price:'1000000'};
const session=(date,price)=>({date,verified:true,prices:new Map([['twse:2330',{date,ordinaryStockVerified:true,price:String(price*10000)}]])});
const inputs=(events=[deposit,buy],prices=[100,110,120,105,125])=>({mode:'paper',events,sessions:dates.map((d,i)=>session(d,prices[i])),expectedSessions:dates,coverageVerified:true,corporateActionsAbsentVerified:true,calendarCoverageVerified:true,flowTimingVerified:true,annualRiskFreeRate:0});
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-12);
test('net liquidation NAV includes full entry and hypothetical exit costs, MDD uses normalized index',()=>{
 const r=buildPortfolioPerformance(inputs());
 assert.equal(r.status,'RESEARCH_PERFORMANCE');
 assert.equal(r.points[0].liquidationAssets,'9994140000');
 const a=Number(r.points[0].liquidationAssets),b=Number(r.points[2].liquidationAssets),c=Number(r.points[3].liquidationAssets),d=Number(r.points[4].liquidationAssets);
 near(r.netTimeWeightedReturn,d/a-1);near(r.maxDrawdown,1-c/b);
 assert.equal(r.drawdownPeakDate,dates[2]);assert.equal(r.drawdownTroughDate,dates[3]);
 assert.equal(r.currentDrawdown,0);
 assert.equal(r.risk,null);assert.equal(r.tradeAuthorized,false);
});
test('external deposits and withdrawals with no investment do not produce returns',()=>{
 const e=[deposit,{seq:2,id:'d2',date:dates[1],kind:'deposit',amount:'5000000000',flowBeforeExposureVerified:true},{seq:3,id:'w',date:dates[3],kind:'withdraw',amount:'2000000000',flowBeforeExposureVerified:true}];
 const r=buildPortfolioPerformance(inputs(e));
 assert.equal(r.status,'RESEARCH_PERFORMANCE');near(r.netTimeWeightedReturn,0);near(r.maxDrawdown,0);
 assert.equal(r.points[3].externalFlow,'-2000000000');
 assert.equal(r.points[4].liquidationAssets,'13000000000');
});
test('flow-adjusted denominator and compounded period returns',()=>{
 const e=[deposit,buy,{seq:3,id:'d2',date:dates[2],kind:'deposit',amount:'5000000000',flowBeforeExposureVerified:true}];
 const r=buildPortfolioPerformance(inputs(e));
 const p=r.points;
 near(p[2].dailyReturn,Number(BigInt(p[2].liquidationAssets)-BigInt(p[1].liquidationAssets)-5000000000n)/Number(BigInt(p[1].liquidationAssets)+5000000000n));
 near(r.monthly.reduce((a,g)=>a*(1+g.netReturn),1)-1,r.netTimeWeightedReturn);
 near(r.weekly.reduce((a,g)=>a*(1+g.netReturn),1)-1,r.netTimeWeightedReturn);
 assert.deepEqual(r.monthly.map(x=>x.period),['2026-11','2026-12']);
 assert.equal(r.monthly[0].observedSessionsOnly,true);
});
test('missing, stale, future or unverified evidence blocks entire performance',()=>{
 const a=inputs();
 assert.equal(buildPortfolioPerformance({...a,calendarCoverageVerified:false}).status,'BLOCKED');
 assert.equal(buildPortfolioPerformance({...a,expectedSessions:dates.slice(1)}).status,'BLOCKED');
 assert.equal(buildPortfolioPerformance({...a,sessions:a.sessions.map((s,i)=>i===1?{...s,prices:new Map()}:s)}).reason,'DAILY_VALUATION_BLOCKED');
 assert.equal(buildPortfolioPerformance({...a,events:[deposit,buy,{seq:3,id:'future',date:'2026-12-02',kind:'deposit',amount:'1'}]}).reason,'LEDGER_REPLAY_FAILED');
 assert.equal(buildPortfolioPerformance(inputs([deposit,buy,{seq:3,id:'d2',date:dates[1],kind:'deposit',amount:'1000000000'}])).reason,'FLOW_TIMING_NOT_SUPPORTED');
});
test('risk measures require explicit risk-free rate and enough observations; flat returns undefined ratios',()=>{
 const d=Array.from({length:22},(_,i)=>'2026-11-'+String(i+1).padStart(2,'0'));
 const a={...inputs([ {...deposit,date:d[0]} ]),sessions:d.map(x=>session(x,100)),expectedSessions:d};
 const r=buildPortfolioPerformance(a);
 assert.equal(r.risk.sessions,21);assert.equal(r.risk.sharpe,null);assert.equal(r.risk.sortino,null);assert.equal(r.risk.annualizedVolatility,0);
 assert.equal(buildPortfolioPerformance({...a,annualRiskFreeRate:undefined}).risk,null);
});
