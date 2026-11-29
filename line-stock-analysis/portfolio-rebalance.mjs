// Deterministic offline allocation-to-share scenario; not an order planner.
// No fills, persistence, broker, LINE or model invocation.
import {comparePortfolioAllocations} from './portfolio-allocation.mjs';
import {replayTradeLedger} from './private-trade-ledger.mjs';
import {tradeCost} from './kgi-trade-cost.mjs';
const BP=10000n,MAX_PRICE=1000000000000n;
const bp=(n,min=0)=>Number.isInteger(n)&&n>=min&&n<=10000;
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false});
const keyOf=h=>h.market+':'+h.code;
const stringify=o=>Object.fromEntries(Object.entries(o).map(([k,v])=>[k,typeof v==='bigint'?String(v):v]));
function exposure(cash,positions,limits){
 let stock=0n;const sectors=new Map(),violations=[];
 for(const [key,h] of positions){
  if(h.shares===0n)continue;
  const v=h.price*h.shares;stock+=v;
  sectors.set(h.sector,(sectors.get(h.sector)||0n)+v);
 }
 const assets=cash+stock;
 if(assets<=0n||cash<0n)return null;
 if(stock*BP>assets*BigInt(limits.stock))violations.push('STOCK_CAP');
 if(cash*BP<assets*BigInt(limits.cash))violations.push('CASH_FLOOR');
 for(const [key,h] of positions)if(h.price*h.shares*BP>assets*BigInt(limits.single))violations.push('POSITION:'+key);
 for(const [key,v] of sectors)if(v*BP>assets*BigInt(limits.sector))violations.push('SECTOR:'+key);
 return {...stringify({cash,stock,assets}),violations};
}
export function simulateRebalance({allocationInput,method,executionPolicy}={}){
 const e=executionPolicy;
 if(e?.ownerPolicyConfirmed!==true||!bp(e.minDriftBps)||!bp(e.maxGrossTurnoverBps,1)||
 !bp(e.maxCostBps,1)||!bp(e.minCashBps)||![1,1000].includes(e.lotSize)||
 typeof e.allowHypotheticalBuys!=='boolean')return blocked('REBALANCE_POLICY_NOT_CONFIRMED');
 const a=comparePortfolioAllocations(allocationInput);
 if(a.status!=='ALLOCATION_RESEARCH')return blocked('ALLOCATION_BLOCKED');
 const candidate=a.candidates.find(x=>x.method===method)?.result;
 if(!candidate)return blocked('ALLOCATION_METHOD_UNAVAILABLE');
 const r=allocationInput.riskInput,p=allocationInput.allocationPolicy,day=a.date;
 const limit={stock:Math.min(a.stockCapBps,p.requestedStockBps),cash:Math.max(e.minCashBps,10000-Math.min(a.stockCapBps,p.requestedStockBps)),single:p.singleStockCapBps,sector:p.sectorCapBps};
 let ledger;
 try{ledger=replayTradeLedger({mode:r.performanceInput.mode,events:r.performanceInput.events,asOfDate:day,coverageVerified:r.performanceInput.coverageVerified,corporateActionsAbsentVerified:r.performanceInput.corporateActionsAbsentVerified})}
 catch{return blocked('LEDGER_REPLAY_FAILED')}
 const q=r.performanceInput.sessions.at(-1).prices,positions=new Map(),weights=new Map(candidate.weights.map(h=>[keyOf(h),h]));
 for(const h of [...ledger.holdings,...candidate.weights]){
  const key=keyOf(h);
  if(positions.has(key))continue;
  const quote=q.get(key),sector=weights.get(key)?.sector??r.sectorEvidence.get(key)?.sector;
  if(quote?.date!==day||quote.ordinaryStockVerified!==true||typeof quote.price!=='string'||
   !/^[1-9]\d{0,12}$/u.test(quote.price)||BigInt(quote.price)>MAX_PRICE||typeof sector!=='string')
   return blocked('MISSING_VERIFIED_REBALANCE_QUOTE');
  const old=ledger.holdings.find(v=>keyOf(v)===key);
  positions.set(key,{market:h.market,code:h.code,sector,price:BigInt(quote.price),shares:BigInt(old?.shares??'0')});
 }
 let cash=BigInt(ledger.cash),turnover=0n,fees=0n,taxes=0n;
 const before=exposure(cash,positions,limit);
 if(!before)return blocked('REBALANCE_VALUATION_INVALID');
 const base=BigInt(before.assets),lot=BigInt(e.lotSize),skipped=[],trades=[],targets=[];
 for(const [key,h] of positions){
  const weight=weights.get(key)?.weightBps??0;
  const desired=base*BigInt(weight)/(BP*h.price*lot)*lot;
  if(desired>9999999n)return blocked('TARGET_QUANTITY_LIMIT');
  const delta=desired-h.shares;
  // Preserve odd-lot residual when board-lot-only was requested.
  const qty=(delta<0n?-delta:delta)/lot*lot;
  targets.push({key,weight,desired,delta,qty});
 }
 function attempt(t,side){
  const h=positions.get(t.key),qty=t.qty;
  if(qty===0n){if(t.delta!==0n)skipped.push({key:t.key,reason:'LOT_RESIDUAL'});return}
  const gross=h.price*qty;
  // Never hide risk-reduction needs behind an ordinary no-trade band.
  if(gross*BP<base*BigInt(e.minDriftBps)&&!(side==='sell'&&before.violations.length)){skipped.push({key:t.key,reason:'DRIFT_BAND'});return}
  if(side==='buy'&&(!e.allowHypotheticalBuys||!a.riskAddGate||a.riskTier!=='NORMAL')){skipped.push({key:t.key,reason:'BUY_RISK_GATE'});return}
  const c=tradeCost({price:h.price,shares:Number(qty),side,discountBps:10000,product:'stock'});
  if(side==='sell'&&c.cash<=0n){skipped.push({key:t.key,reason:'NONPOSITIVE_PROCEEDS'});return}
  if((turnover+gross)*BP>base*BigInt(e.maxGrossTurnoverBps)){skipped.push({key:t.key,reason:'TURNOVER_BUDGET'});return}
  if((fees+taxes+c.fee+c.tax)*BP>base*BigInt(e.maxCostBps)){skipped.push({key:t.key,reason:'COST_BUDGET'});return}
  const nextCash=cash+(side==='sell'?c.cash:-c.cash);
  const next={...h,shares:h.shares+(side==='sell'?-qty:qty)};
  const copy=new Map(positions);copy.set(t.key,next);
  const after=exposure(nextCash,copy,limit);
  if(!after||(side==='buy'&&after.violations.length)){skipped.push({key:t.key,reason:'POST_BUY_LIMIT'});return}
  positions.set(t.key,next);cash=nextCash;turnover+=gross;fees+=c.fee;taxes+=c.tax;
  trades.push(stringify({market:h.market,code:h.code,side,shares:qty,referencePrice:h.price,gross,fee:c.fee,tax:c.tax}));
 }
 // Largest deviation first; stable identity breaks ties.
 const ranked=targets.sort((a,b)=>{
  const x=a.qty*positions.get(a.key).price,y=b.qty*positions.get(b.key).price;
  return x>y?-1:x<y?1:a.key.localeCompare(b.key);
 });
 for(const t of ranked)if(t.delta<0n)attempt(t,'sell');
 for(const t of ranked)if(t.delta>0n)attempt(t,'buy');
 const after=exposure(cash,positions,limit);
 if(!after||base-BigInt(after.assets)!==fees+taxes)return blocked('REBALANCE_CONSERVATION_FAILED');
 return {status:'REBALANCE_RESEARCH',date:day,method,riskTier:a.riskTier,
  before,after,limits:limit,trades,skipped,estimatedFees:String(fees),estimatedTaxes:String(taxes),
  grossTurnover:String(turnover),grossTurnoverRatio:Number(turnover)/Number(base),
  estimatedCosts:String(fees+taxes),limitsSatisfied:after.violations.length===0,
  targetWeightsMet:targets.every(t=>positions.get(t.key).shares===t.desired),
  holdings:[...positions.values()].filter(h=>h.shares>0n).map(h=>stringify(h)),
  researchOnly:true,tradeAuthorized:false,rebalanceAuthorized:false,
  closePriceScenarioOnly:true,individualDecisionApprovalNotEvaluated:true};
}
