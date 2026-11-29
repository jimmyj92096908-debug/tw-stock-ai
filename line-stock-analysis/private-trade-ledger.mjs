// Offline replay only. No broker, database, orders, or LINE transport.
// Amounts are integer NT$0.0001, serialized as decimal strings.
// Weighted-average basis, including entry fees; allocate sold basis by
// integer division, retain the residual in the remaining shares.
import {tradeCost} from './kgi-trade-cost.mjs';
const MAX=10n**24n, PRICE_MAX=1000000000000n;
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const hashOk=s=>typeof s==='string'&&/^[a-f0-9]{64}$/u.test(s);
function amount(s,allowZero=false,limit=MAX){
 if(typeof s!=='string'||!/^(0|[1-9]\d{0,24})$/u.test(s))throw Error('Invalid amount');
 const x=BigInt(s);
 if(x>limit||(!allowZero&&x===0n))throw Error('Amount outside bounds');
 return x;
}
function instrument(e){
 if(!['twse','tpex'].includes(e.market)||typeof e.code!=='string'||!/^[1-9]\d{3}$/u.test(e.code)||['1589','1808'].includes(e.code)||e.ordinaryStockVerified!==true)throw Error('Unverified ordinary stock');
 return e.market+':'+e.code;
}
const textAmounts=o=>Object.fromEntries(Object.entries(o).map(([k,v])=>[k,typeof v==='bigint'?String(v):v]));
export function replayTradeLedger({mode,events,asOfDate,coverageVerified,corporateActionsAbsentVerified}={}){
 if(!['paper','statement'].includes(mode)||!dateOk(asOfDate)||!Array.isArray(events)||events.length>20000||
 coverageVerified!==true||corporateActionsAbsentVerified!==true)throw Error('Ledger coverage unverified');
 const ids=new Set(),receipts=new Set(),positions=new Map(),fills=[];
 let cash=0n,contributed=0n,realized=0n,fees=0n,taxes=0n,previous='';
 for(let i=0;i<events.length;i++){
  const e=events[i];
  if(!e||e.seq!==i+1||typeof e.id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/u.test(e.id)||ids.has(e.id)||
   !dateOk(e.date)||e.date<previous||e.date>asOfDate)throw Error('Invalid or duplicate ledger event');
  ids.add(e.id);previous=e.date;
  if(mode==='statement'){
   // Each hash must identify a unique verified statement row, not an entire file.
   if(e.statementRowVerified!==true||!hashOk(e.statementRowSha256)||receipts.has(e.statementRowSha256))throw Error('Statement row unverified or duplicated');
   receipts.add(e.statementRowSha256);
  }else if(e.statementRowVerified===true||e.statementRowSha256!==undefined)throw Error('Paper and statement modes cannot mix');
  if(e.kind==='deposit'||e.kind==='withdraw'){
   const x=amount(e.amount);
   if(e.kind==='deposit'){cash+=x;contributed+=x}
   else{if(x>cash)throw Error('Insufficient cash for withdrawal');cash-=x;contributed-=x}
   continue;
  }
  if(!['buy','sell'].includes(e.kind))throw Error('Unsupported ledger event');
  const key=instrument(e);
  if(!Number.isSafeInteger(e.shares)||e.shares<1||e.shares>9999999)throw Error('Invalid shares');
  const price=amount(e.price,false,PRICE_MAX),qty=BigInt(e.shares),gross=price*qty;
  let fee,tax;
  if(mode==='paper'){
   if(e.fee!==undefined||e.tax!==undefined)throw Error('Paper costs cannot be overridden');
   const r=tradeCost({price,shares:e.shares,side:e.kind,product:'stock',discountBps:10000});
   fee=r.fee;tax=r.tax;
  }else{
   fee=amount(e.fee,true,gross);tax=amount(e.tax,true,gross);
   if(e.kind==='buy'&&tax!==0n)throw Error('Unexpected buy-side tax');
   // Confirm actual transaction-specific charges against the statement,
   // not estimated rounding; no discount inferred or applied in this mode.
  }
  const p=positions.get(key)||{market:e.market,code:e.code,shares:0n,grossBasis:0n,feeBasis:0n};
  let realizedFill=0n,allocatedBasis=0n;
  if(e.kind==='buy'){
   const debit=gross+fee+tax;
   if(debit>cash)throw Error('Insufficient cash for buy');
   if(p.shares+qty>9999999n)throw Error('Position quantity limit');
   cash-=debit;p.shares+=qty;p.grossBasis+=gross;p.feeBasis+=fee;
  }else{
   if(qty>p.shares)throw Error('Oversell');
   const credit=gross-fee-tax;
   if(cash+credit<0n)throw Error('Insufficient cash after sale charges');
   const g=p.grossBasis*qty/p.shares,f=p.feeBasis*qty/p.shares;
   allocatedBasis=g+f;realizedFill=credit-allocatedBasis;
   cash+=credit;realized+=realizedFill;p.shares-=qty;p.grossBasis-=g;p.feeBasis-=f;
  }
  fees+=fee;taxes+=tax;
  if(p.shares===0n)positions.delete(key);else positions.set(key,p);
  fills.push(textAmounts({id:e.id,date:e.date,kind:e.kind,market:e.market,code:e.code,shares:qty,gross,fee,tax,allocatedBasis,realizedNet:realizedFill,cashAfter:cash}));
 }
 const holdings=[...positions.values()].sort((a,b)=>(a.market+':'+a.code).localeCompare(b.market+':'+b.code)).map(p=>textAmounts({...p,totalBasis:p.grossBasis+p.feeBasis}));
 const remainingBasis=[...positions.values()].reduce((a,p)=>a+p.grossBasis+p.feeBasis,0n);
 // Conservation identity on trade-date accounting basis, before mark-to-market.
 if(cash+remainingBasis!==contributed+realized)throw Error('Ledger conservation failed');
 return {mode,asOfDate,estimatedCosts:mode==='paper',researchOnly:true,tradeAuthorized:false,
 ...textAmounts({cash,netExternalContributions:contributed,realizedNet:realized,fees,taxes,remainingBasis}),
 holdings,fills};
}
export function markTradeLedger(ledger,{date,verified,prices}={}){
 if(!ledger||ledger.researchOnly!==true||date!==ledger.asOfDate||verified!==true||!(prices instanceof Map))return {status:'BLOCKED_UNVERIFIED_VALUATION'};
 let marketValue=0n,exitCosts=0n;
 for(const h of ledger.holdings){
  const q=prices.get(h.market+':'+h.code);
  if(q?.date!==date||q.ordinaryStockVerified!==true)return {status:'BLOCKED_MISSING_QUOTE'};
  let p;
  try{p=amount(q.price,false,PRICE_MAX)}catch{return {status:'BLOCKED_MISSING_QUOTE'}}
  const sale=tradeCost({price:p,shares:Number(h.shares),side:'sell',discountBps:10000,product:'stock'});
  marketValue+=sale.gross;exitCosts+=sale.fee+sale.tax;
 }
 const cash=BigInt(ledger.cash),basis=BigInt(ledger.remainingBasis);
 const unrealized=marketValue-basis,net=unrealized-exitCosts;
 return {status:'RESEARCH_VALUATION',date,estimatedExitCosts:true,tradeAuthorized:false,
 ...textAmounts({marketValue,grossAssets:cash+marketValue,estimatedExitCostsAmount:exitCosts,
 liquidationAssets:cash+marketValue-exitCosts,unrealizedAfterEntryFees:unrealized,
 estimatedUnrealizedNet:net,totalEstimatedNetProfit:BigInt(ledger.realizedNet)+net})};
}
