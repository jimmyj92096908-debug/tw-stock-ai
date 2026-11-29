// Offline decision candidate only. No API, order, schedule or model invocation.
// Inputs must be independently verified by a future approved adapter.
// Monetary values use integer NT$0.0001; percentages use integer basis points.
import {roundTrip,tradeCost} from './kgi-trade-cost.mjs';
import {replayTrailing,trailingPolicyOk} from './trailing-profit.mjs';
const MAX=1000000000000n, BP=10000n;
const keys=['stopLossBps','maxPositionBps','cashReserveBps','minExpectedNetBps','maxIncrementalStressLossBps'];
const bps=(n,min=1,max=10000)=>Number.isInteger(n)&&n>=min&&n<=max;
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const validId=h=>h&&['twse','tpex'].includes(h.market)&&typeof h.code==='string'&&/^[1-9]\d{3}$/u.test(h.code)&&!['1589','1808'].includes(h.code);
const validShares=n=>Number.isSafeInteger(n)&&n>0&&n<=9999999;
function integer(s,zero=false){
 if(typeof s!=='string'||!/^(0|[1-9]\d{0,12})$/u.test(s))return null;
 const x=BigInt(s);return x<=MAX&&(zero||x>0n)?x:null;
}
function price(s){
 if(typeof s!=='string'||!/^\d{1,9}(?:\.\d{1,4})?$/u.test(s))return null;
 const [a,b='']=s.split('.'),x=BigInt(a)*10000n+BigInt(b.padEnd(4,'0'));
 return x>0n&&x<=MAX?x:null;
}
function result(action,reason,extra={}){
 return {action,reason,researchOnly:true,tradeAuthorized:false,...extra};
}
function policyOk(p){
 return p?.ownerPolicyConfirmed===true&&keys.every(k=>bps(p[k],k==='cashReserveBps'?0:1))&&p.maxPositionBps+p.cashReserveBps<=10000&&
 (p.takeProfitMode==='fixed'?bps(p.takeProfitBps):p.takeProfitMode==='trailing'&&trailingPolicyOk(p.trailing));
}
function matches(s,h,date){
 return s&&s.verified===true&&s.market===h.market&&s.code===h.code&&s.tradeDate===date;
}
export function evaluatePosition({snapshot,quotes,expectedTradeDate,target,policy,signal,proposedAddShares,trailingHistory}={}){
 // This function reviews ONE existing holding; do not execute concurrent
 // proposals from a stale snapshot. All thresholds are explicitly supplied.
 if(!policyOk(policy))return result('WAIT','POLICY_NOT_CONFIRMED');
 if(!dateOk(expectedTradeDate)||quotes?.verified!==true||quotes.date!==expectedTradeDate||!(quotes.prices instanceof Map))return result('WAIT','SESSION_UNVERIFIED');
 if(!snapshot||!Array.isArray(snapshot.holdings)||!snapshot.holdings.length||snapshot.holdings.length>50||!validId(target))return result('WAIT','PORTFOLIO_INVALID');
 const cash=integer(snapshot.cash,true);
 if(cash===null)return result('WAIT','CASH_UNKNOWN');
 const holdings=new Map();let assets=cash;
 for(const h of snapshot.holdings){
  if(!validId(h)||!validShares(h.shares)||integer(h.cost)===null)return result('WAIT','HOLDING_INVALID');
  const k=h.market+':'+h.code,q=quotes.prices.get(k);
  if(holdings.has(k))return result('WAIT','DUPLICATE_HOLDING');
  const p=q?.date===expectedTradeDate&&q?.ordinaryStockVerified===true?price(q.close):null;
  if(p===null)return result('WAIT','INCOMPLETE_VERIFIED_VALUATION');
  const value=p*BigInt(h.shares);
  holdings.set(k,{h,p,value});assets+=value;
 }
 const found=holdings.get(target.market+':'+target.code);
 if(!found||assets<=0n)return result('WAIT','POSITION_NOT_FOUND');
 const {h,p,value}=found;
 const current=roundTrip({buyPrice:BigInt(h.cost),sellPrice:p,shares:h.shares,product:'stock',discountBps:10000});
 const net=current.netProfit*BP,entry=current.buy.cash;
 const metrics={tradeDate:expectedTradeDate,estimatedNetProfit:String(current.netProfit),entryCost:String(entry),grossAssets:String(assets),positionValue:String(value)};
 const verified=matches(signal,h,expectedTradeDate);
 // Risk exits take precedence over profit and any potential addition.
 if(net<=-BigInt(policy.stopLossBps)*entry)return result('STOP_LOSS_REVIEW','NET_LOSS_LIMIT',metrics);
 if(verified&&signal.thesis==='invalid')return result('STOP_LOSS_REVIEW','VERIFIED_THESIS_INVALID',metrics);
 if(value*BP>assets*BigInt(policy.maxPositionBps))return result('TRIM_REVIEW','POSITION_CAP_EXCEEDED',metrics);
 if(cash*BP<assets*BigInt(policy.cashReserveBps))return result('TRIM_REVIEW','CASH_RESERVE_SHORTFALL',metrics);
 if(policy.takeProfitMode==='fixed'){
  if(net>=BigInt(policy.takeProfitBps)*entry)return result('TAKE_PROFIT_REVIEW','NET_PROFIT_TARGET',metrics);
 }else{
  const trail=replayTrailing({holding:h,history:trailingHistory,policy:policy.trailing,expectedTradeDate,currentClose:quotes.prices.get(h.market+':'+h.code).close});
  metrics.trailing=trail;
  if(trail.status==='BLOCKED')return result('WAIT',trail.reason,metrics);
  if(trail.status==='TRIGGERED')return result('TAKE_PROFIT_REVIEW',trail.reason,metrics);
  // A changed holding epoch must not weaken an existing active protection
  // line. Until an approved carry-forward adapter exists, no active-trail add.
  if(trail.status==='ACTIVE')return result('HOLD_REVIEW','ACTIVE_TRAIL_ADD_REBASE_UNVERIFIED',metrics);
 }
 // No averaging down, no addition while net loss, and no invented forecasts.
 if(net<0n)return result('HOLD_REVIEW','ADD_BLOCKED_NET_LOSS',metrics);
 if(!verified||signal.thesis!=='valid')return result('WAIT','SIGNAL_NOT_VERIFIED',metrics);
 if(signal.modelReleaseApproved!==true||signal.forecastApproved!==true||signal.marketRegime!=='favorable'||signal.trendConfirmed!==true||signal.portfolioRiskPass!==true||signal.sectorRiskPass!==true)return result('HOLD_REVIEW','ADD_SIGNAL_OR_RISK_GATE_BLOCKED',metrics);
 if(!validShares(proposedAddShares)||h.shares+proposedAddShares>9999999)return result('HOLD_REVIEW','ADD_SIZE_NOT_PROVIDED_OR_INVALID',metrics);
 const exit=price(signal.expectedExitPrice),stress=price(signal.stressExitPrice);
 if(exit===null||stress===null||exit<=p||stress>=p)return result('HOLD_REVIEW','ADD_SCENARIO_INVALID',metrics);
 const buy=tradeCost({price:p,shares:proposedAddShares,side:'buy',product:'stock',discountBps:10000});
 const postAssets=assets-buy.fee,postCash=cash-buy.cash,postValue=value+buy.gross;
 if(postAssets<=0n||postCash<0n||postCash*BP<postAssets*BigInt(policy.cashReserveBps))return result('HOLD_REVIEW','ADD_CASH_LIMIT',metrics);
 if(postValue*BP>postAssets*BigInt(policy.maxPositionBps))return result('HOLD_REVIEW','ADD_POSITION_CAP',metrics);
 const gain=roundTrip({buyPrice:p,sellPrice:exit,shares:proposedAddShares,product:'stock',discountBps:10000});
 if(gain.netProfit*BP<BigInt(policy.minExpectedNetBps)*gain.buy.cash)return result('HOLD_REVIEW','ADD_NET_EDGE_INSUFFICIENT',metrics);
 const stressed=roundTrip({buyPrice:p,sellPrice:stress,shares:proposedAddShares,product:'stock',discountBps:10000});
 const stressLoss=stressed.netProfit<0n?-stressed.netProfit:0n;
 if(stressLoss*BP>assets*BigInt(policy.maxIncrementalStressLossBps))return result('HOLD_REVIEW','ADD_STRESS_BUDGET_EXCEEDED',metrics);
 return result('ADD_REVIEW','ALL_ADD_CANDIDATE_GATES_PASS',{...metrics,proposedAddShares,estimatedEntryCash:String(buy.cash),scenarioNetProfit:String(gain.netProfit),scenarioIncrementalStressLoss:String(stressLoss),postCash:String(postCash),postGrossAssets:String(postAssets),postPositionValue:String(postValue)});
}
