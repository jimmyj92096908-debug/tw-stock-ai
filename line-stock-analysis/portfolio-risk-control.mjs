// Offline research candidate. No trade authorization, broker, DB or LINE IO.
// Rebuild performance and final holdings from one ledger and quote history.
import {buildPortfolioPerformance} from './portfolio-performance.mjs';
import {replayTradeLedger} from './private-trade-ledger.mjs';
import {tradeCost} from './kgi-trade-cost.mjs';
import {evaluatePosition} from './portfolio-decision.mjs';
const BP=10000n,MAX=1000000000000n;
const bp=(n,min=1)=>Number.isInteger(n)&&n>=min&&n<=10000;
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false});
const review=(action,reason,more={})=>({action,reason,researchOnly:true,tradeAuthorized:false,...more});
function policyOk(p){
 return p?.ownerPolicyConfirmed===true&&bp(p.recoveryBps,0)&&bp(p.warningBps)&&bp(p.defensiveBps)&&
 p.recoveryBps<p.warningBps&&p.warningBps<p.defensiveBps&&
 bp(p.normalStockCapBps)&&bp(p.warningStockCapBps,0)&&bp(p.defensiveStockCapBps,0)&&
 p.defensiveStockCapBps<=p.warningStockCapBps&&p.warningStockCapBps<=p.normalStockCapBps&&
 bp(p.singleStockCapBps)&&bp(p.sectorCapBps)&&p.singleStockCapBps<=p.sectorCapBps;
}
function riskTier(points,p){
 let tier='NORMAL';
 for(const x of points){
  const d=x.drawdown*10000;
  if(!Number.isFinite(d)||d<0||d>10000)return null;
  // A recovery threshold below warning avoids rapid mode switching.
  if(d>=p.defensiveBps-1e-8)tier='DEFENSIVE';
  else if(tier!=='NORMAL'&&d<=p.recoveryBps+1e-8)tier='NORMAL';
  else if(tier==='NORMAL'&&d>=p.warningBps-1e-8)tier='CAUTION';
 }
 return tier;
}
function exposure(cash,positions,p,cap){
 const sectors=new Map();let stock=0n;
 for(const h of positions.values()){
  const value=h.price*BigInt(h.shares);stock+=value;
  sectors.set(h.sector,(sectors.get(h.sector)||0n)+value);
 }
 const total=cash+stock;
 if(cash<0n||total<=0n)return null;
 const violations=[];
 if(stock*BP>total*BigInt(cap))violations.push('TOTAL_STOCK_CAP');
 for(const [key,h] of positions)if(h.price*BigInt(h.shares)*BP>total*BigInt(p.singleStockCapBps))violations.push('STOCK:'+key);
 for(const [key,value] of sectors)if(value*BP>total*BigInt(p.sectorCapBps))violations.push('SECTOR:'+key);
 const weights=Object.fromEntries([...sectors].sort(([a],[b])=>a.localeCompare(b)).map(([k,v])=>[k,Number(v)/Number(total)]));
 return {grossAssets:String(total),cash:String(cash),stockValue:String(stock),
  stockWeight:Number(stock)/Number(total),cashWeight:Number(cash)/Number(total),sectorWeights:weights,violations};
}
function prepare({performanceInput,expectedTradeDate,policy,sectorEvidence}={}){
 if(!policyOk(policy))return blocked('RISK_POLICY_NOT_CONFIRMED');
 if(!performanceInput||performanceInput.sessions?.at(-1)?.date!==expectedTradeDate||!(sectorEvidence instanceof Map))return blocked('RISK_INPUT_UNVERIFIED');
 const performance=buildPortfolioPerformance(performanceInput);
 if(performance.status!=='RESEARCH_PERFORMANCE')return blocked('PERFORMANCE_BLOCKED');
 const tier=riskTier(performance.points,policy);
 if(tier===null)return blocked('DRAWDOWN_INVALID');
 const cap=tier==='NORMAL'?policy.normalStockCapBps:tier==='CAUTION'?policy.warningStockCapBps:policy.defensiveStockCapBps;
 let ledger;
 try{ledger=replayTradeLedger({mode:performanceInput.mode,events:performanceInput.events,asOfDate:expectedTradeDate,
 coverageVerified:performanceInput.coverageVerified,corporateActionsAbsentVerified:performanceInput.corporateActionsAbsentVerified})}
 catch{return blocked('LEDGER_REPLAY_FAILED')}
 const cash=BigInt(ledger.cash),positions=new Map(),session=performanceInput.sessions.at(-1);
 if(ledger.holdings.length>50)return blocked('HOLDING_LIMIT');
 for(const h of ledger.holdings){
  const key=h.market+':'+h.code,s=sectorEvidence.get(key),q=session.prices.get(key);
  if(s?.verified!==true||s.date!==expectedTradeDate||typeof s.sector!=='string'||!/^[A-Za-z0-9_-]{1,40}$/u.test(s.sector))
   return blocked('SECTOR_CLASSIFICATION_UNVERIFIED');
  // Same quote and final holdings as the performance calculation.
  const price=BigInt(q.price),shares=Number(h.shares);
  positions.set(key,{...h,price,shares,sector:s.sector});
 }
 const before=exposure(cash,positions,policy,cap);
 if(!before)return blocked('RISK_VALUATION_INVALID');
 return {status:'READY',tier,cap,cash,positions,before,ledger,performance};
}
export function reviewPortfolioRisk(input={}){
 const x=prepare(input);
 if(x.status!=='READY')return x;
 const {tier,cap,cash,positions,before,performance}=x,p=input.policy;
 const base={status:'RISK_REVIEW',researchOnly:true,tradeAuthorized:false,date:input.expectedTradeDate,
 tier,stockCapBps:cap,currentDrawdown:performance.currentDrawdown,maxDrawdown:performance.maxDrawdown,
 before,addPermittedByCurrentRisk:tier==='NORMAL'&&before.violations.length===0};
 // Explicit sell-only scenario. Never infer an optimal sell list or execute.
 if(input.reductions===undefined)return {...base,scenario:null};
 if(!Array.isArray(input.reductions)||!input.reductions.length||input.reductions.length>50)return {...base,scenario:{status:'BLOCKED',reason:'INVALID_REDUCTION_LIST'}};
 const afterPositions=new Map(positions),seen=new Set(),sales=[];let afterCash=cash,feeTotal=0n,taxTotal=0n;
 for(const r of input.reductions){
  const key=r?.market+':'+r?.code,h=afterPositions.get(key);
  if(!h||seen.has(key)||!Number.isSafeInteger(r.shares)||r.shares<1||r.shares>h.shares)
   return {...base,scenario:{status:'BLOCKED',reason:'INVALID_REDUCTION'}};
  seen.add(key);
  const sale=tradeCost({price:h.price,shares:r.shares,side:'sell',product:'stock',discountBps:10000});
  if(sale.cash<=0n)return {...base,scenario:{status:'BLOCKED',reason:'NONPOSITIVE_SALE_PROCEEDS'}};
  afterCash+=sale.cash;feeTotal+=sale.fee;taxTotal+=sale.tax;
  if(r.shares===h.shares)afterPositions.delete(key);else afterPositions.set(key,{...h,shares:h.shares-r.shares});
  sales.push({market:r.market,code:r.code,shares:r.shares,gross:String(sale.gross),estimatedFee:String(sale.fee),estimatedTax:String(sale.tax),estimatedNetProceeds:String(sale.cash)});
 }
 const after=exposure(afterCash,afterPositions,p,cap);
 if(!after||BigInt(before.grossAssets)-BigInt(after.grossAssets)!==feeTotal+taxTotal)
  return {...base,scenario:{status:'BLOCKED',reason:'SCENARIO_CONSERVATION_FAILED'}};
 return {...base,scenario:{status:after.violations.length?'LIMITS_STILL_EXCEEDED':'ALL_LIMITS_MET',
  estimatedCosts:String(feeTotal+taxTotal),estimatedFee:String(feeTotal),estimatedTax:String(taxTotal),after,sales,
  closePriceScenarioOnly:true}};
}
// Explicit wrapper for the existing single-position candidate. The original
// decision function remains a low-level research module; this wrapper is not
// deployed. No add can pass without fresh, matching aggregate risk evidence.
export function evaluateRiskControlledPosition({riskInput,target,positionPolicy,signal,proposedAddShares,trailingHistory}={}){
 const x=prepare(riskInput);
 if(x.status!=='READY')return review('WAIT',x.reason);
 const h=x.positions.get(target?.market+':'+target?.code);
 if(!h)return review('WAIT','POSITION_NOT_FOUND');
 const pos=[];
 const prices=new Map();
 for(const [key,r] of x.positions){
  const gross=BigInt(r.grossBasis),qty=BigInt(r.shares);
  if(gross%qty!==0n||gross/qty>MAX)return review('WAIT','EXACT_AVERAGE_COST_UNAVAILABLE');
  pos.push({market:r.market,code:r.code,shares:r.shares,cost:String(gross/qty)});
  const p=r.price;
  prices.set(key,{date:riskInput.expectedTradeDate,ordinaryStockVerified:true,close:String(p/10000n)+'.'+String(p%10000n).padStart(4,'0')});
 }
 const d=evaluatePosition({snapshot:{cash:String(x.cash),holdings:pos},quotes:{verified:true,date:riskInput.expectedTradeDate,prices},
  expectedTradeDate:riskInput.expectedTradeDate,target,policy:positionPolicy,signal,proposedAddShares,trailingHistory});
 const metrics={portfolioTier:x.tier,portfolioViolations:x.before.violations,currentDrawdown:x.performance.currentDrawdown};
 // Preserve existing stop/trim/profit review precedence; aggregate risk
 // blocks additions, not risk-reducing exits. No automatic trade size.
 if(['STOP_LOSS_REVIEW','TRIM_REVIEW','TAKE_PROFIT_REVIEW'].includes(d.action))return {...d,...metrics};
 if(x.tier!=='NORMAL'||x.before.violations.length)return review('HOLD_REVIEW','PORTFOLIO_RISK_BLOCKS_ADD',metrics);
 if(d.action!=='ADD_REVIEW')return {...d,...metrics};
 const buy=tradeCost({price:h.price,shares:proposedAddShares,side:'buy',product:'stock',discountBps:10000});
 const post=new Map(x.positions);
 post.set(target.market+':'+target.code,{...h,shares:h.shares+proposedAddShares});
 const after=exposure(x.cash-buy.cash,post,riskInput.policy,x.cap);
 if(!after||after.violations.length)return review('HOLD_REVIEW','POST_ADD_PORTFOLIO_LIMIT', {...metrics,postAddViolations:after?.violations??[]});
 return {...d,...metrics,postAddExposure:after,estimatedPositionBasis:true};
}
