// Research-only, ordinary stock, full KGI fees. No orders, IO or live signals.
// Replay complete, independently verified session history for one holding epoch.
import {roundTrip,stockBreakEven2026} from './kgi-trade-cost.mjs';
const BP=10000n,MAX=1000000000000n;
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const int=(n,min,max)=>Number.isInteger(n)&&n>=min&&n<=max;
function scaled(s){
 if(typeof s!=='string'||!/^\d{1,9}(?:\.\d{1,4})?$/u.test(s))return null;
 const [a,b='']=s.split('.'),x=BigInt(a)*10000n+BigInt(b.padEnd(4,'0'));
 return x>0n&&x<=MAX?x:null;
}
const max=(...a)=>a.reduce((x,y)=>x>y?x:y);
const ceil=(a,b)=>(a+b-1n)/b;
export function trailingPolicyOk(p){
 return p&&int(p.activationNetBps,1,10000)&&int(p.drawdownBps,1,9999)&&
 int(p.atrMultiplierHundredths,100,1000)&&typeof p.breakEvenFloor==='boolean';
}
function blocked(reason){return {status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false}}
export function replayTrailing(input={}){
 return replayEpoch(input,null);
}
function replayEpoch({holding,history,policy,expectedTradeDate,currentClose}={},seed){
 if(!trailingPolicyOk(policy))return blocked('TRAILING_POLICY_INVALID');
 if(!holding||!['twse','tpex'].includes(holding.market)||typeof holding.code!=='string'||
 !/^[1-9]\d{3}$/u.test(holding.code)||['1589','1808'].includes(holding.code)||
 !int(holding.shares,1,9999999)||typeof holding.cost!=='string'||
 !/^[1-9]\d{0,12}$/u.test(holding.cost)||BigInt(holding.cost)>MAX)return blocked('TRAILING_HOLDING_INVALID');
 if(!dateOk(expectedTradeDate)||!history||history.verified!==true||
 history.sessionCoverageVerified!==true||history.holdingEpochVerified!==true||
 history.corporateActionFreeVerified!==true||history.positionUnchangedVerified!==true||
 history.market!==holding.market||history.code!==holding.code||
 history.cost!==holding.cost||history.shares!==holding.shares||
 !dateOk(history.epochStart)||!Array.isArray(history.rows)||!history.rows.length||history.rows.length>2000)
 return blocked('TRAILING_HISTORY_UNVERIFIED');
 // No same-session close if acquisition timing is unknown: adapter must bind
 // the first eligible completed close after the position was established.
 if(history.rows[0]?.date!==history.epochStart||history.rows.at(-1)?.date!==expectedTradeDate)
 return blocked('TRAILING_HISTORY_RANGE_MISMATCH');
 if(policy.breakEvenFloor&&expectedTradeDate>='2027-07-05')return blocked('TRAILING_TICK_POLICY_UNVERIFIED');
 const cost=BigInt(holding.cost),observed=scaled(currentClose);
 if(observed===null||scaled(history.rows.at(-1)?.close)!==observed)return blocked('TRAILING_CURRENT_CLOSE_MISMATCH');
 const floor=policy.breakEvenFloor?stockBreakEven2026(cost,holding.shares):0n;
 if(floor===null)return blocked('TRAILING_BREAK_EVEN_UNAVAILABLE');
 let high=seed?BigInt(seed.highWater):0n;
 let line=seed?.protectionLine!=null?BigInt(seed.protectionLine):0n;
 let activatedOn=seed?.activatedOn??null,triggeredOn=seed?.triggeredOn??null,triggerReason=seed?.reason??null,previous='';
 // Preserve the prior protection line even if the new holding cost changes.
 // A triggered state stays sticky until a full exit is independently verified.
 if(activatedOn!==null&&triggeredOn===null)line=max(line,floor);
 for(const r of history.rows){
  const p=scaled(r?.close),atr=scaled(r?.atr14);
  if(!dateOk(r?.date)||r.date<=previous||r.date>expectedTradeDate||
   r.verified!==true||r.ordinaryStockVerified!==true||p===null||atr===null)
   return blocked('TRAILING_ROW_UNVERIFIED');
  previous=r.date;
  high=max(high,p);
  const trip=roundTrip({buyPrice:cost,sellPrice:p,shares:holding.shares,product:'stock',discountBps:10000});
  if(activatedOn===null&&trip.netProfit*BP>=BigInt(policy.activationNetBps)*trip.buy.cash)activatedOn=r.date;
  if(activatedOn===null||triggeredOn!==null)continue;
  // First check the previous protection line, then ratchet at this close.
  // The ATR line uses the highest verified close minus current ATR multiple.
  // No intraday fills or claim of actual exit. A trigger remains sticky.
  if(line>0n&&p<=line){triggeredOn=r.date;triggerReason='TRAILING_LINE_BREACHED';continue}
  const pctLine=ceil(high*(BP-BigInt(policy.drawdownBps)),BP);
  const atrLine=high-ceil(atr*BigInt(policy.atrMultiplierHundredths),100n);
  line=max(line,pctLine,atrLine,floor);
  if(p<=line){triggeredOn=r.date;triggerReason='TRAILING_LINE_BREACHED';continue}
  if(r.structureVerified===true&&r.bearishStructureBreak===true){triggeredOn=r.date;triggerReason='VERIFIED_SMC_REVERSAL'}
 }
 return {status:triggeredOn?'TRIGGERED':activatedOn?'ACTIVE':'INACTIVE',
 highWater:String(high),protectionLine:activatedOn?String(line):null,activatedOn,triggeredOn,
 reason:triggerReason,researchOnly:true,tradeAuthorized:false};
}


// One verified position change only. A later multi-transition ledger adapter
// must replay the entire chain; caller-supplied state is never accepted.
export function replayTrailingTransition({prior,current,transition,policy}={}){
 if(!prior||!current||!transition||!trailingPolicyOk(policy))return blocked('TRANSITION_INPUT_INVALID');
 const before=replayTrailing({...prior,policy});
 if(before.status==='BLOCKED')return blocked('TRANSITION_PRIOR_REPLAY_BLOCKED');
 const a=prior.holding,b=current.holding;
 if(!a||!b||a.market!==b.market||a.code!==b.code||
 !int(b.shares,1,9999999)||typeof b.cost!=='string'||!/^[1-9]\d{0,12}$/u.test(b.cost)||BigInt(b.cost)>MAX)
  return blocked('TRANSITION_HOLDING_MISMATCH');
 if(transition.verified!==true||transition.singleFillVerified!==true||
 transition.noInterveningSessionVerified!==true||transition.corporateActionFreeVerified!==true||
 transition.fillBeforeFirstCloseVerified!==true||transition.costBasisVerified!==true||
 transition.market!==a.market||transition.code!==a.code||
 !dateOk(transition.tradeDate)||transition.tradeDate<=prior.expectedTradeDate||
 transition.tradeDate!==current.history?.epochStart||
 transition.previousCompletedSession!==prior.expectedTradeDate||
 transition.nextCompletedSession!==current.history?.epochStart||
 !int(transition.shares,1,9999999)||!['add','reduce'].includes(transition.kind))
  return blocked('TRANSITION_EVIDENCE_UNVERIFIED');
 const fill=scaled(transition.fillPrice);
 if(fill===null)return blocked('TRANSITION_FILL_INVALID');
 if(transition.kind==='add'){
  if(before.status==='TRIGGERED')return blocked('ADD_AFTER_TRAILING_TRIGGER');
  if(before.protectionLine!==null&&fill<=BigInt(before.protectionLine))
   return blocked('ADD_AT_OR_BELOW_PROTECTION_LINE');
  if(b.shares!==a.shares+transition.shares||
   BigInt(b.cost)*BigInt(b.shares)!==BigInt(a.cost)*BigInt(a.shares)+fill*BigInt(transition.shares))
   return blocked('TRANSITION_COST_OR_QUANTITY_MISMATCH');
 }else{
  // Partial reduction only; full liquidation is a separate lifecycle event.
  if(b.shares!==a.shares-transition.shares||b.cost!==a.cost)
   return blocked('TRANSITION_COST_OR_QUANTITY_MISMATCH');
 }
 const after=replayEpoch({...current,policy},before);
 if(after.status==='BLOCKED')return after;
 return {...after,transitionKind:transition.kind,priorProtectionLine:before.protectionLine,
  priorHighWater:before.highWater,transitionDate:transition.tradeDate,
  transitionVerifiedByAdapter:true,estimatedFeeBasis:true};
}
