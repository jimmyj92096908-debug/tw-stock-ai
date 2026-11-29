// Offline research weights, NOT a rebalance order or a model release.
// Average-linkage HRP, inverse volatility and equal-weight benchmark.
// All history is supplied by a future independently verified adapter.
import {reviewPortfolioRisk} from './portfolio-risk-control.mjs';
import {solveERC} from './erc-weights.mjs';
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,tradeAuthorized:false});
const sum=a=>a.reduce((x,y)=>x+y,0);
const bp=(n,min=0)=>Number.isInteger(n)&&n>=min&&n<=10000;
const keyOf=h=>h.market+':'+h.code;
const validId=h=>h&&['twse','tpex'].includes(h.market)&&typeof h.code==='string'&&/^[1-9]\d{3}$/u.test(h.code)&&!['1589','1808'].includes(h.code);
function clusterOrder(cov){
 const n=cov.length,dist=cov.map((r,i)=>r.map((v,j)=>Math.sqrt(Math.max(0,(1-Math.max(-1,Math.min(1,v/Math.sqrt(cov[i][i]*cov[j][j]))))/2))));
 let groups=Array.from({length:n},(_,i)=>[i]);
 while(groups.length>1){
  let best=Infinity,a=0,b=1;
  for(let i=0;i<groups.length;i++)for(let j=i+1;j<groups.length;j++){
   let d=0;for(const u of groups[i])for(const v of groups[j])d+=dist[u][v];
   d/=groups[i].length*groups[j].length;
   if(d<best){best=d;a=i;b=j}
  }
  groups[a]=[...groups[a],...groups[b]];groups.splice(b,1);
 }
 return groups[0];
}
function variance(w,cov){
 let v=0;for(let i=0;i<w.length;i++)for(let j=0;j<w.length;j++)v+=w[i]*w[j]*cov[i][j];
 return v>=-1e-12?Math.max(0,v):NaN;
}
function clusterVariance(ids,cov){
 const inv=ids.map(i=>1/cov[i][i]),total=sum(inv),w=Array(cov.length).fill(0);
 ids.forEach((i,j)=>w[i]=inv[j]/total);
 return variance(w,cov);
}
function hrp(cov){
 const order=clusterOrder(cov),w=Array(cov.length).fill(1);
 function split(ids){
  if(ids.length<2)return;
  const m=Math.floor(ids.length/2),a=ids.slice(0,m),b=ids.slice(m);
  const va=clusterVariance(a,cov),vb=clusterVariance(b,cov);
  // Degenerate zero-variance clusters: equal allocation if both zero.
  const alpha=va+vb>0?vb/(va+vb):.5;
  for(const i of a)w[i]*=alpha;
  for(const i of b)w[i]*=1-alpha;
  split(a);split(b);
 }
 split(order);return w;
}
function candidateWeights(raw,cov,assets,policy,cap){
 // Conservative clipping; never redistribute capped amounts, hold in cash.
 const budget=Math.min(policy.requestedStockBps,cap)/10000;
 const total=sum(raw);
 if(!(total>0)||raw.some(v=>!Number.isFinite(v)||v<0))return null;
 let w=raw.map(v=>Math.min(v/total*budget,policy.singleStockCapBps/10000));
 const sectors=new Map();
 assets.forEach((a,i)=>{const s=sectors.get(a.sector)||[];s.push(i);sectors.set(a.sector,s)});
 for(const ids of sectors.values()){
  const s=sum(ids.map(i=>w[i])),cap=policy.sectorCapBps/10000;
  if(s>cap)for(const i of ids)w[i]*=cap/s;
 }
 const vol=Math.sqrt(252*variance(w,cov));
 if(!Number.isFinite(vol))return null;
 // Target is an upper bound: never lever up to achieve it.
 if(policy.annualVolTargetBps!==undefined&&vol>policy.annualVolTargetBps/10000)
  w=w.map(x=>x*(policy.annualVolTargetBps/10000)/vol);
 // Round down, then retain all residual basis points as cash.
 const b=w.map(v=>Math.max(0,Math.floor(v*10000+1e-9)));
 const stockBps=sum(b),sectorBps={};
 assets.forEach((a,i)=>sectorBps[a.sector]=(sectorBps[a.sector]||0)+b[i]);
 if(stockBps>Math.min(policy.requestedStockBps,cap)||b.some(v=>v>policy.singleStockCapBps)||Object.values(sectorBps).some(v=>v>policy.sectorCapBps))return null;
 const weights=b.map(v=>v/10000),annualVolatility=Math.sqrt(252*variance(weights,cov));
 // Rounding individual weights may raise covariance-based vol if assets
 // hedge one another. Reject rather than silently claim compliance.
 if(!Number.isFinite(annualVolatility)||policy.annualVolTargetBps!==undefined&&annualVolatility>policy.annualVolTargetBps/10000+1e-12)return null;
 return {stockBps,cashBps:10000-stockBps,sectorBps,annualVolatility,weights:assets.map((a,i)=>({market:a.market,code:a.code,sector:a.sector,weightBps:b[i]}))};
}
export function comparePortfolioAllocations({riskInput,history,allocationPolicy}={}){
 const p=allocationPolicy;
 if(p?.ownerPolicyConfirmed!==true||!bp(p.requestedStockBps)||!bp(p.singleStockCapBps,1)||!bp(p.sectorCapBps,1)||
 p.singleStockCapBps>p.sectorCapBps||p.annualVolTargetBps!==undefined&&!bp(p.annualVolTargetBps,1))return blocked('ALLOCATION_POLICY_NOT_CONFIRMED');
 const risk=reviewPortfolioRisk(riskInput);
 if(risk.status!=='RISK_REVIEW')return blocked('AGGREGATE_RISK_UNVERIFIED');
 if(p.singleStockCapBps>riskInput.policy.singleStockCapBps||p.sectorCapBps>riskInput.policy.sectorCapBps)return blocked('ALLOCATION_LIMIT_EXCEEDS_RISK_POLICY');
 if(history?.verified!==true||history.calendarCoverageVerified!==true||history.totalReturnBasisVerified!==true||history.pointInTimeVerified!==true||
 !Array.isArray(history.dates)||history.dates.length<60||history.dates.length>1000||history.dates.at(-1)!==risk.date||
 !Array.isArray(history.assets)||history.assets.length<2||history.assets.length>30)return blocked('ALLOCATION_HISTORY_UNVERIFIED');
 let prev='';
 for(const d of history.dates){if(!dateOk(d)||d<=prev)return blocked('ALLOCATION_SESSION_ORDER');prev=d}
 const assets=[...history.assets].sort((a,b)=>keyOf(a).localeCompare(keyOf(b))),seen=new Set();
 for(const a of assets){
  if(!validId(a)||seen.has(keyOf(a))||a.ordinaryStockVerified!==true||a.currentListingVerified!==true||a.classificationVerified!==true||
   a.classificationDate!==risk.date||typeof a.sector!=='string'||!/^[A-Za-z0-9_-]{1,40}$/u.test(a.sector)||['__proto__','constructor','prototype'].includes(a.sector)||
   !Array.isArray(a.returns)||a.returns.length!==history.dates.length||a.returns.some(v=>typeof v!=='number'||!Number.isFinite(v)||v<=-1||v>10))return blocked('ALLOCATION_ASSET_UNVERIFIED');
  const known=riskInput.sectorEvidence.get(keyOf(a));
  if(known&&known.sector!==a.sector)return blocked('ALLOCATION_SECTOR_MISMATCH');
  seen.add(keyOf(a));
 }
 const m=history.dates.length,centered=assets.map(a=>{const mean=sum(a.returns)/m;return a.returns.map(r=>r-mean)});
 const cov=centered.map(a=>centered.map(b=>sum(a.map((v,i)=>v*b[i]))/(m-1)));
 if(cov.some((r,i)=>!Number.isFinite(r[i])||r[i]<=1e-12))return blocked('ALLOCATION_DEGENERATE_VARIANCE');
 const methods=[['EQUAL_WEIGHT',assets.map(()=>1)],['INVERSE_VOLATILITY',cov.map((r,i)=>1/Math.sqrt(r[i]))],['HRP_AVERAGE_LINKAGE',hrp(cov)]];
 const candidates=methods.map(([method,w])=>({method,result:candidateWeights(w,cov,assets,p,risk.stockCapBps)}));
 const erc=solveERC(cov);
 // Capping and rounding may destroy exact risk parity. Report BOTH the
 // unconstrained solver diagnostics and the actual constrained risk shares.
 const constrained=erc?candidateWeights(erc.weights,cov,assets,p,risk.stockCapBps):null;
 let constrainedRiskShares=null;
 if(constrained){
  const w=constrained.weights.map(h=>h.weightBps/10000),v=variance(w,cov);
  if(v>0)constrainedRiskShares=w.map((x,i)=>({code:assets[i].code,market:assets[i].market,share:x*sum(cov[i].map((c,j)=>c*w[j]))/v}));
 }
 candidates.push({method:'EQUAL_RISK_CONTRIBUTION',result:constrained,
  diagnostics:erc?{iterations:erc.iterations,unconstrainedMaxResidual:erc.maxResidual,
    unconstrainedRiskShares:erc.contributionShares,constrainedRiskShares,
    constrainedParityGuaranteed:false}:null,
  unavailableReason:erc?(constrained?null:'CONSTRAINT_CHECK_FAILED'):'COVARIANCE_OR_CONVERGENCE_BLOCKED'});
 return {status:'ALLOCATION_RESEARCH',date:risk.date,riskTier:risk.tier,riskAddGate:risk.addPermittedByCurrentRisk,
  stockCapBps:risk.stockCapBps,observations:m,annualizationSessions:252,estimator:'sample_covariance',
  researchOnly:true,tradeAuthorized:false,rebalanceAuthorized:false,candidates};
}
