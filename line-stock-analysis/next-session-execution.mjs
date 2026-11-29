// Offline next-session opening-price scenario, not actual fills or orders.
// No intraday hindsight for sizing: use prior-session verified volume.
// Daily OHLC can disprove a proposed fill but cannot establish queue priority.
import {tradeCost,stockTick2026} from './kgi-trade-cost.mjs';
const BP=10000n,MAX=1000000000000n;
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const hashOk=s=>typeof s==='string'&&/^[a-f0-9]{64}$/u.test(s);
const integer=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
function amount(s,max=MAX,zero=false){
 if(typeof s!=='string'||!/^(0|[1-9]\d{0,24})$/u.test(s))return null;
 const x=BigInt(s);return x<=max&&(zero||x>0n)?x:null;
}
const ceil=(a,b)=>(a+b-1n)/b;
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false});
const noFill=reason=>({status:'NO_FILL_SCENARIO',reason,researchOnly:true,tradeAuthorized:false});
const txt=o=>Object.fromEntries(Object.entries(o).map(([k,v])=>[k,typeof v==='bigint'?String(v):v]));
function snap(p,side){
 if(p<=0n||p>MAX)return null;
 const tick=stockTick2026(p);
 const q=(side==='buy'?ceil(p,tick):p/tick)*tick;
 if(q<=0n||q>MAX||q%stockTick2026(q)!==0n)return null;
 return q;
}
export function simulateNextSession({signal,calendar,prior,bar,policy,account}={}){
 if(policy?.researchPolicyConfirmed!==true||!integer(policy.slippageBps,0,1000)||
 !integer(policy.maxPriorVolumeParticipationBps,1,10000)||policy.lotSize!==1000)
 return blocked('EXECUTION_POLICY_INVALID');
 // Board-lot-only for daily regular-session OHLC; odd-lot execution needs
 // separate market observations and is intentionally unsupported.
 if(!signal||!['twse','tpex'].includes(signal.market)||typeof signal.code!=='string'||
 !/^[1-9]\d{3}$/u.test(signal.code)||['1589','1808'].includes(signal.code)||
 !['buy','sell'].includes(signal.side)||!integer(signal.shares,1000,9999000)||signal.shares%1000!==0||
 !dateOk(signal.date)||signal.afterCloseVerified!==true||!hashOk(signal.evidenceSha256))
 return blocked('SIGNAL_UNVERIFIED');
 if(calendar?.verified!==true||!Array.isArray(calendar.sessions)||calendar.sessions.length<2||calendar.sessions.length>3000||
 calendar.sessions.some((d,i)=>!dateOk(d)||(i>0&&d<=calendar.sessions[i-1])))return blocked('CALENDAR_UNVERIFIED');
 const i=calendar.sessions.indexOf(signal.date),next=calendar.sessions[i+1];
 if(i<0||!next||next>='2027-07-05')return blocked('NEXT_SESSION_OR_TICK_RULE_UNVERIFIED');
 const same=(r,d)=>r?.verified===true&&r.market===signal.market&&r.code===signal.code&&r.date===d&&
 r.ordinaryStockVerified===true&&r.currentListingVerified===true&&hashOk(r.evidenceSha256);
 if(!same(prior,signal.date)||prior.completedSessionVerified!==true||!integer(prior.volumeShares,0,Number.MAX_SAFE_INTEGER))
 return blocked('PRIOR_VOLUME_UNVERIFIED');
 if(!same(bar,next)||bar.regularSessionVerified!==true||bar.corporateActionFreeVerified!==true||
 bar.priceLimitsVerified!==true||typeof bar.suspended!=='boolean')return blocked('EXECUTION_BAR_UNVERIFIED');
 if(bar.suspended)return noFill('SUSPENDED');
 const o=amount(bar.open),h=amount(bar.high),l=amount(bar.low),c=amount(bar.close),
 up=amount(bar.upperLimit),down=amount(bar.lowerLimit);
 if([o,h,l,c,up,down].some(x=>x===null)||l>o||l>c||h<o||h<c||down>l||up<h||
 [o,h,l,c,up,down].some(x=>x%stockTick2026(x)!==0n))return blocked('INVALID_EXECUTION_OHLC_OR_LIMITS');
 if(!integer(bar.volumeShares,0,Number.MAX_SAFE_INTEGER))return blocked('EXECUTION_VOLUME_UNVERIFIED');
 if(bar.volumeShares===0)return noFill('ZERO_VOLUME');
 // Do not assume one can join the adverse price-limit queue at the open.
 if(signal.side==='buy'&&o===up||signal.side==='sell'&&o===down)return noFill('ADVERSE_LIMIT_AT_OPEN');
 const cash=amount(account?.cash,10n**24n,true);
 if(account?.verified!==true||account.date!==signal.date||cash===null||
 !integer(account.availableShares,0,9999999))return blocked('ACCOUNT_UNVERIFIED');
 if(signal.side==='sell'&&signal.shares>account.availableShares)return blocked('SELL_EXCEEDS_POSITION');
 // Ex ante participation cap from the PREVIOUS completed session only.
 const cap=BigInt(prior.volumeShares)*BigInt(policy.maxPriorVolumeParticipationBps)/BP/1000n*1000n;
 const qty=Number(cap<BigInt(signal.shares)?cap:BigInt(signal.shares));
 if(qty<1000)return noFill('PRIOR_VOLUME_CAP');
 const raw=signal.side==='buy'?ceil(o*(BP+BigInt(policy.slippageBps)),BP):o*(BP-BigInt(policy.slippageBps))/BP;
 const fill=snap(raw,signal.side);
 if(fill===null||fill<down||fill>up)return noFill('SLIPPAGE_OUTSIDE_LIMITS');
 // Later daily range/volume are feasibility rejection checks only, never
 // used to choose an improved price or increase the prior-fixed quantity.
 if(fill<l||fill>h||bar.volumeShares<qty)return noFill('DAILY_BAR_CANNOT_SUPPORT_SCENARIO');
 const cost=tradeCost({price:fill,shares:qty,side:signal.side,product:'stock',discountBps:10000});
 if(signal.side==='buy'&&cost.cash>cash)return noFill('INSUFFICIENT_CASH_AT_EXECUTION');
 if(signal.side==='sell'&&cost.cash<=0n)return noFill('NONPOSITIVE_NET_PROCEEDS');
 const afterCash=cash+(signal.side==='buy'?-cost.cash:cost.cash);
 const afterShares=account.availableShares+(signal.side==='buy'?qty:-qty);
 if(afterShares>9999999)return noFill('POSITION_QUANTITY_LIMIT');
 return {status:'FILL_SCENARIO',researchOnly:true,tradeAuthorized:false,actualExecutionVerified:false,
 signalDate:signal.date,executionDate:next,market:signal.market,code:signal.code,side:signal.side,
 requestedShares:signal.shares,scenarioShares:qty,unfilledShares:signal.shares-qty,
 ...txt({referenceOpen:o,scenarioPrice:fill,gross:cost.gross,fee:cost.fee,tax:cost.tax,
 cashAfter:afterCash,slippageCost:(signal.side==='buy'?fill-o:o-fill)*BigInt(qty)}),
 sharesAfter:afterShares,priorVolumeCapShares:String(cap),estimatedCosts:true,
 evidence:{signalSha256:signal.evidenceSha256,priorSha256:prior.evidenceSha256,barSha256:bar.evidenceSha256}};
}
