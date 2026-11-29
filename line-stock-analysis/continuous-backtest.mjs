// Offline replay of frozen after-close signals; no fitting or order routing.
// All source evidence must be authenticated by a future trusted adapter.
import {createHash} from 'node:crypto';
import {simulateNextSession} from './next-session-execution.mjs';
import {replayTradeLedger,markTradeLedger} from './private-trade-ledger.mjs';
import {buildPortfolioPerformance} from './portfolio-performance.mjs';
const hash=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const hashOk=x=>typeof x==='string'&&/^[a-f0-9]{64}$/u.test(x);
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const keyOf=x=>x.market+':'+x.code;
const block=(reason,date=null)=>({status:'BLOCKED',reason,date,researchOnly:true,tradeAuthorized:false,modelRelease:'BLOCKED'});
const idOk=x=>x&&['twse','tpex'].includes(x.market)&&typeof x.code==='string'&&/^[1-9]\d{3}$/u.test(x.code)&&!['1589','1808'].includes(x.code);
export function replayContinuousBacktest({sessions,calendar,signals,initialCash,executionPolicy,evidence,annualRiskFreeRate}={}){
 if(evidence?.pointInTimeVerified!==true||evidence?.corporateActionsAbsentVerified!==true||
 evidence?.historicalFeePolicyVerified!==true||evidence?.historicalTickPolicyVerified!==true||
 evidence?.frozenSignalRosterVerified!==true||!hashOk(evidence?.strategyConfigSha256))return block('BACKTEST_EVIDENCE_UNVERIFIED');
 if(executionPolicy?.researchPolicyConfirmed!==true||executionPolicy.lotSize!==1000||
 !Number.isInteger(executionPolicy.slippageBps)||executionPolicy.slippageBps<0||executionPolicy.slippageBps>1000||
 !Number.isInteger(executionPolicy.maxPriorVolumeParticipationBps)||executionPolicy.maxPriorVolumeParticipationBps<1||executionPolicy.maxPriorVolumeParticipationBps>10000)return block('EXECUTION_POLICY_INVALID');
 if(!Array.isArray(sessions)||sessions.length<2||sessions.length>1000||!Array.isArray(signals)||signals.length>2000||
 sessions.length*(signals.length+1)>1000000||typeof initialCash!=='string'||!/^[1-9]\d{0,23}$/u.test(initialCash))
 return block('BACKTEST_INPUT_LIMIT');
 if(calendar?.verified!==true||!Array.isArray(calendar.sessions)||calendar.sessions.length!==sessions.length||
 sessions.some((s,i)=>!dateOk(s?.date)||s.date!==calendar.sessions[i]||(i>0&&s.date<=sessions[i-1].date)||
 s.verified!==true||!(s.bars instanceof Map)||s.bars.size>100))return block('BACKTEST_CALENDAR_UNVERIFIED');
 const dates=calendar.sessions,index=new Map(dates.map((d,i)=>[d,i])),byDate=new Map(),seen=new Set();
 for(const s of signals){
  if(!idOk(s)||!index.has(s.date)||index.get(s.date)===dates.length-1||s.afterCloseVerified!==true||!hashOk(s.evidenceSha256)||
  !['buy','sell'].includes(s.side)||!Number.isSafeInteger(s.shares)||s.shares<1000||s.shares>9999000||s.shares%1000!==0)
   return block('SIGNAL_ROSTER_INVALID');
  const k=s.date+':'+keyOf(s);
  if(seen.has(k))return block('DUPLICATE_DAILY_INSTRUMENT_SIGNAL');
  seen.add(k);const group=byDate.get(s.date)||[];group.push(s);byDate.set(s.date,group);
 }
 // Stable, predeclared priority, independent of next-session prices.
 for(const group of byDate.values())group.sort((a,b)=>Number(a.side==='buy')-Number(b.side==='buy')||keyOf(a).localeCompare(keyOf(b)));
 const orderedSignals=[...byDate.entries()].sort(([a],[b])=>a.localeCompare(b)).flatMap(([,v])=>v);
 const events=[{seq:1,id:'initial-capital',date:dates[0],kind:'deposit',amount:initialCash}];
 const valuations=[],executions=[];
 const ledgerAt=date=>replayTradeLedger({mode:'paper',events,asOfDate:date,coverageVerified:true,corporateActionsAbsentVerified:true});
 try{
 for(let i=0;i<sessions.length;i++){
  const session=sessions[i],date=session.date;
  if(i>0){
   const prior=sessions[i-1];
   let ledger=ledgerAt(prior.date);
   // Do not fund opening buys with this same session's hypothetical sells.
   // Previous-day cash is trade-date cash, not verified settled cash.
   let buyBudget=BigInt(ledger.cash);
   for(const signal of byDate.get(prior.date)||[]){
    const key=keyOf(signal),before=ledger.holdings.find(h=>keyOf(h)===key);
    const actualCash=BigInt(ledger.cash),available=signal.side==='buy'?(buyBudget<actualCash?buyBudget:actualCash):actualCash;
    const result=simulateNextSession({signal,calendar,prior:prior.bars.get(key),bar:session.bars.get(key),policy:executionPolicy,
     account:{verified:true,date:prior.date,cash:String(available),availableShares:Number(before?.shares??'0')}});
    if(result.status==='BLOCKED')return block('EXECUTION:'+result.reason,date);
    executions.push({signalDate:prior.date,executionDate:date,market:signal.market,code:signal.code,side:signal.side,...result});
    if(result.status!=='FILL_SCENARIO')continue;
    const event={seq:events.length+1,id:'fill-'+events.length,date,kind:signal.side,market:signal.market,code:signal.code,
     ordinaryStockVerified:true,price:result.scenarioPrice,shares:result.scenarioShares};
    const cashDelta=BigInt(result.cashAfter)-available;
    if(signal.side==='buy')buyBudget+=cashDelta;
    events.push(event);ledger=ledgerAt(date);
    const last=ledger.fills.at(-1),holding=ledger.holdings.find(h=>keyOf(h)===key);
    if(BigInt(ledger.cash)!==actualCash+cashDelta||last.fee!==result.fee||last.tax!==result.tax||
     Number(holding?.shares??'0')!==result.sharesAfter)return block('EXECUTION_LEDGER_MISMATCH',date);
   }
  }
  const ledger=ledgerAt(date),prices=new Map();
  for(const h of ledger.holdings){
   const key=keyOf(h),bar=session.bars.get(key);
   if(bar?.verified!==true||bar.completedSessionVerified!==true||bar.date!==date||bar.market!==h.market||bar.code!==h.code||
    bar.ordinaryStockVerified!==true||bar.currentListingVerified!==true||bar.corporateActionFreeVerified!==true||
    !hashOk(bar.evidenceSha256)||bar.suspended!==false)return block('HELD_POSITION_CLOSE_UNVERIFIED',date);
   prices.set(key,{date,ordinaryStockVerified:true,price:bar.close});
  }
  const valuation={date,verified:true,prices};
  if(markTradeLedger(ledger,valuation).status!=='RESEARCH_VALUATION')return block('DAILY_VALUATION_BLOCKED',date);
  valuations.push(valuation);
 }
 const performance=buildPortfolioPerformance({mode:'paper',events,sessions:valuations,expectedSessions:dates,coverageVerified:true,
 corporateActionsAbsentVerified:true,calendarCoverageVerified:true,flowTimingVerified:true,annualRiskFreeRate});
 if(performance.status!=='RESEARCH_PERFORMANCE')return block('PERFORMANCE:'+performance.reason);
 const ledger=ledgerAt(dates.at(-1));
 return {status:'CONTINUOUS_RESEARCH_REPLAY',researchOnly:true,tradeAuthorized:false,modelRelease:'BLOCKED',
 frozenSignalsOnly:true,settledCashVerified:false,actualExecutionVerified:false,signalCount:signals.length,
 filledSignals:executions.filter(x=>x.status==='FILL_SCENARIO').length,noFillSignals:executions.filter(x=>x.status==='NO_FILL_SCENARIO').length,
 signalRosterSha256:hash(orderedSignals.map(s=>[s.date,s.market,s.code,s.side,s.shares,s.evidenceSha256])),
 strategyConfigSha256:evidence.strategyConfigSha256,ledger,performance,executions};
 }catch{return block('REPLAY_OR_ACCOUNTING_EXCEPTION')}
}
