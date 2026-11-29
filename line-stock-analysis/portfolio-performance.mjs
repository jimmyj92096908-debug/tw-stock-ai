// Offline portfolio performance; no database, quotes fetch, broker or orders.
// Trade-date, estimated liquidation NAV, ordinary stocks, full KGI fees.
// All external flows after the initial observation must be independently
// verified as occurring before exposure in the following valuation interval.
import {replayTradeLedger,markTradeLedger} from './private-trade-ledger.mjs';
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false});
const external=e=>e.kind==='deposit'||e.kind==='withdraw';
function weekKey(s){
 const d=new Date(s+'T00:00:00Z');
 d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);
 return d.toISOString().slice(0,10);
}
function groups(points,key){
 const m=new Map();
 for(const p of points.slice(1)){
  const k=key(p.date),g=m.get(k)||{period:k,firstReturnDate:p.date,lastReturnDate:p.date,sessions:0,factor:1};
  g.lastReturnDate=p.date;g.sessions++;g.factor*=1+p.dailyReturn;m.set(k,g);
 }
 return [...m.values()].map(({factor,...g})=>({...g,netReturn:factor-1,observedSessionsOnly:true}));
}
function riskStats(returns,annualRiskFreeRate){
 if(returns.length<20||typeof annualRiskFreeRate!=='number'||!Number.isFinite(annualRiskFreeRate)||annualRiskFreeRate<=-1||annualRiskFreeRate>1)return null;
 const n=returns.length,rf=Math.expm1(Math.log1p(annualRiskFreeRate)/252);
 const xs=returns.map(r=>r-rf),avg=xs.reduce((a,b)=>a+b,0)/n;
 const sd=Math.sqrt(xs.reduce((a,b)=>a+(b-avg)**2,0)/(n-1));
 const downside=Math.sqrt(xs.reduce((a,b)=>a+Math.min(0,b)**2,0)/n);
 return {sessions:n,annualizationSessions:252,annualRiskFreeRate,
  annualizedVolatility:sd*Math.sqrt(252),
  sharpe:sd>1e-12?avg/sd*Math.sqrt(252):null,
  sortino:downside>1e-12?avg/downside*Math.sqrt(252):null};
}
export function buildPortfolioPerformance({mode,events,sessions,expectedSessions,coverageVerified,corporateActionsAbsentVerified,calendarCoverageVerified,flowTimingVerified,annualRiskFreeRate}={}){
 if(coverageVerified!==true||corporateActionsAbsentVerified!==true||calendarCoverageVerified!==true||flowTimingVerified!==true)return blocked('PERFORMANCE_EVIDENCE_UNVERIFIED');
 if(!Array.isArray(events)||events.length>20000||!Array.isArray(sessions)||sessions.length<2||sessions.length>2000||
 !Array.isArray(expectedSessions)||expectedSessions.length!==sessions.length||events.length*sessions.length>2000000)return blocked('PERFORMANCE_INPUT_LIMIT');
 let previous='';
 for(let i=0;i<sessions.length;i++){
  const s=sessions[i];
  if(!dateOk(s?.date)||s.date<=previous||s.date!==expectedSessions[i]||s.verified!==true||!(s.prices instanceof Map))return blocked('SESSION_COVERAGE_MISMATCH');
  previous=s.date;
 }
 const finalDate=sessions.at(-1).date;
 // Validate the entire ledger, including ordering and future events, first.
 try{replayTradeLedger({mode,events,asOfDate:finalDate,coverageVerified,corporateActionsAbsentVerified})}
 catch{return blocked('LEDGER_REPLAY_FAILED')}
 let cursor=0,previousNav=null,previousContributions=null,index=1,peak=1,peakDate=sessions[0].date,maxDrawdown=0,drawdownPeakDate=null,drawdownTroughDate=null;
 const points=[];
 for(const s of sessions){
  const start=cursor;
  while(cursor<events.length&&events[cursor].date<=s.date)cursor++;
  if(previousNav!==null){
   let sawTrade=false;
   for(const e of events.slice(start,cursor)){
    if(external(e)){
     if(e.flowBeforeExposureVerified!==true||sawTrade)return blocked('FLOW_TIMING_NOT_SUPPORTED');
    }else sawTrade=true;
   }
  }
  let ledger,v;
  try{
   ledger=replayTradeLedger({mode,events:events.slice(0,cursor),asOfDate:s.date,coverageVerified,corporateActionsAbsentVerified});
   v=markTradeLedger(ledger,s);
  }catch{return blocked('LEDGER_REPLAY_FAILED')}
  if(v.status!=='RESEARCH_VALUATION')return blocked('DAILY_VALUATION_BLOCKED');
  const nav=BigInt(v.liquidationAssets),contributions=BigInt(ledger.netExternalContributions);
  if(nav<=0n)return blocked('NONPOSITIVE_NAV');
  let dailyReturn=null,flow=null;
  if(previousNav!==null){
   flow=contributions-previousContributions;
   const denominator=previousNav+flow;
   if(denominator<=0n)return blocked('NONPOSITIVE_FLOW_ADJUSTED_BASE');
   dailyReturn=Number(nav-denominator)/Number(denominator);
   const factor=Number(nav)/Number(denominator);
   if(!Number.isFinite(factor)||factor<=0)return blocked('RETURN_NUMERIC_RANGE');
   index*=factor;
   if(!Number.isFinite(index)||index<=0)return blocked('RETURN_NUMERIC_RANGE');
  }
  if(index>peak){peak=index;peakDate=s.date}
  const drawdown=Math.max(0,1-index/peak);
  if(drawdown>maxDrawdown){maxDrawdown=drawdown;drawdownPeakDate=peakDate;drawdownTroughDate=s.date}
  points.push({date:s.date,grossAssets:v.grossAssets,liquidationAssets:v.liquidationAssets,
   realizedNet:ledger.realizedNet,estimatedUnrealizedNet:v.estimatedUnrealizedNet,totalEstimatedNetProfit:v.totalEstimatedNetProfit,
   externalFlow:flow===null?null:String(flow),dailyReturn,normalizedIndex:index*100,drawdown});
  previousNav=nav;previousContributions=contributions;
 }
 const rs=points.slice(1).map(p=>p.dailyReturn);
 return {status:'RESEARCH_PERFORMANCE',researchOnly:true,tradeAuthorized:false,
  valuation:'estimated_liquidation',flowConvention:'verified_before_interval_exposure',firstObservationIsBaseline:true,
  startDate:sessions[0].date,endDate:finalDate,observations:points.length,netTimeWeightedReturn:index-1,
  maxDrawdown,drawdownPeakDate,drawdownTroughDate,currentDrawdown:points.at(-1).drawdown,
  weekly:groups(points,weekKey),monthly:groups(points,s=>s.slice(0,7)),yearly:groups(points,s=>s.slice(0,4)),
  risk:riskStats(rs,annualRiskFreeRate),points};
}
