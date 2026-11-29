// Offline chronological research protocol, not a fitted model or backtest.
// Calendar, feature availability and execution evidence need real adapters.
import {createHash} from 'node:crypto';
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
const int=(v,a,b)=>Number.isInteger(v)&&v>=a&&v<=b;
const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const hashOk=x=>typeof x==='string'&&/^[a-f0-9]{64}$/u.test(x);
const blocked=reason=>({status:'BLOCKED',reason,researchOnly:true,modelRelease:'BLOCKED',tradeAuthorized:false});
const methods=['EQUAL_WEIGHT','INVERSE_VOLATILITY','HRP_AVERAGE_LINKAGE','EQUAL_RISK_CONTRIBUTION'];
export function buildWalkForwardPlan({sessions,calendarCoverageVerified,policy}={}){
 if(calendarCoverageVerified!==true||!Array.isArray(sessions)||sessions.length>3000||
 sessions.some((d,i)=>!dateOk(d)||(i>0&&d<=sessions[i-1])))return blocked('CALENDAR_UNVERIFIED');
 const p=policy;
 if(p?.researchPolicyConfirmed!==true||!int(p.trainSessions,60,1500)||!int(p.validationSessions,5,252)||
 !int(p.holdoutSessions,20,500)||!int(p.labelHorizonSessions,1,120)||!int(p.embargoSessions,0,120)||
 !int(p.minFolds,2,30)||p.trainSessions<=p.labelHorizonSessions)return blocked('PROTOCOL_POLICY_INVALID');
 const n=sessions.length,hold=n-p.holdoutSessions;
 // Reserve an additional purge/embargo gap before the untouched holdout.
 const gap=p.labelHorizonSessions+p.embargoSessions;
 const limit=hold-gap;
 let first=p.trainSessions+gap,folds=[];
 for(let start=first;start+p.validationSessions<=limit;start+=p.validationSessions){
  const trainEnd=start-gap-1,trainStart=trainEnd-p.trainSessions+1;
  const valEnd=start+p.validationSessions-1;
  folds.push({id:folds.length+1,trainStart:sessions[trainStart],trainEnd:sessions[trainEnd],
   trainLabelEnd:sessions[trainEnd+p.labelHorizonSessions],
   validationStart:sessions[start],validationEnd:sessions[valEnd],
   validationDates:sessions.slice(start,valEnd+1),trainDates:sessions.slice(trainStart,trainEnd+1)});
 }
 if(folds.length<p.minFolds||folds.length>100)return blocked('INSUFFICIENT_FOLDS');
 const spec={trainSessions:p.trainSessions,validationSessions:p.validationSessions,holdoutSessions:p.holdoutSessions,
 labelHorizonSessions:p.labelHorizonSessions,embargoSessions:p.embargoSessions,minFolds:p.minFolds};
 const manifest={version:1,sessions:[...sessions],policy:spec,folds,holdoutStart:sessions[hold],holdoutEnd:sessions[n-1],holdoutDates:sessions.slice(hold)};
 return {status:'RESEARCH_PLAN',...manifest,planSha256:digest(manifest),researchOnly:true,modelRelease:'BLOCKED',tradeAuthorized:false};
}
// Evidence contract for training rows. All dates must be observed sessions;
// publication/label availability is validated separately from event date.
// No training against a validation or holdout label.
export function auditFoldTraining({planInput,foldId,rows}={}){
 const plan=buildWalkForwardPlan(planInput);
 if(plan.status!=='RESEARCH_PLAN')return blocked('PLAN_BLOCKED');
 const fold=plan.folds.find(f=>f.id===foldId);
 if(!fold||!Array.isArray(rows)||!rows.length||rows.length>200000)return blocked('TRAINING_ROWS_INVALID');
 const train=new Set(fold.trainDates),index=new Map(plan.sessions.map((d,i)=>[d,i])),ids=new Set();
 for(const r of rows){
  const i=index.get(r?.signalDate),end=index.get(r?.labelEndDate);
  if(!r||typeof r.id!=='string'||!r.id||ids.has(r.id)||!train.has(r.signalDate)||
   r.featureAvailabilityVerified!==true||r.labelAvailabilityVerified!==true||!hashOk(r.featureEvidenceSha256)||!hashOk(r.labelEvidenceSha256)||
   !dateOk(r.featureAvailableDate)||r.featureAvailableDate>r.signalDate||
   !Number.isInteger(end)||end!==i+plan.policy.labelHorizonSessions||
   !dateOk(r.labelAvailableDate)||r.labelAvailableDate<r.labelEndDate||
   r.labelAvailableDate>fold.trainLabelEnd||r.labelAvailableDate>=fold.validationStart)
   return blocked('TRAINING_TIME_OR_EVIDENCE_VIOLATION');
  ids.add(r.id);
 }
 return {status:'TRAINING_CHRONOLOGY_PASS',planSha256:plan.planSha256,foldId,rows:rows.length,
  rowEvidenceSha256:digest(rows.map(r=>[r.id,r.signalDate,r.featureAvailableDate,r.labelEndDate,r.labelAvailableDate,r.featureEvidenceSha256,r.labelEvidenceSha256])),
  researchOnly:true,modelRelease:'BLOCKED',tradeAuthorized:false};
}
// Compare already-computed validation net returns, not price or return
// generation. All registered methods must cover exactly the same dates.
// No holdout values accepted. Never optimize thresholds using holdout.
export function compareValidationEvidence({planInput,candidates,selectionPolicy}={}){
 const plan=buildWalkForwardPlan(planInput);
 if(plan.status!=='RESEARCH_PLAN')return blocked('PLAN_BLOCKED');
 const p=selectionPolicy;
 if(p?.researchPolicyConfirmed!==true||!int(p.maxDrawdownBps,1,10000)||
 !Array.isArray(p.registeredMethods)||p.registeredMethods.length<2||p.registeredMethods.length>4||
 new Set(p.registeredMethods).size!==p.registeredMethods.length||p.registeredMethods.some(m=>!methods.includes(m)))
 return blocked('SELECTION_POLICY_INVALID');
 if(!Array.isArray(candidates)||candidates.length!==p.registeredMethods.length)return blocked('CANDIDATE_ROSTER_MISMATCH');
 const seen=new Set(),metrics=[];
 for(const c of candidates){
  if(!c||!p.registeredMethods.includes(c.method)||seen.has(c.method)||c.planSha256!==plan.planSha256||
   c.fullKgiFeesVerified!==true||c.executionLagVerified!==true||c.pointInTimeVerified!==true||
   c.continuousPortfolioVerified!==true||!hashOk(c.strategyConfigSha256)||!Array.isArray(c.folds)||c.folds.length!==plan.folds.length)
   return blocked('CANDIDATE_EVIDENCE_UNVERIFIED');
  seen.add(c.method);
  let nav=1,peak=1,mdd=0;
  for(let k=0;k<plan.folds.length;k++){
   const f=plan.folds[k],e=c.folds[k];
   if(e?.id!==f.id||!hashOk(e.trainingAuditSha256)||!hashOk(e.executionEvidenceSha256)||
    !Array.isArray(e.returns)||e.returns.length!==f.validationDates.length)return blocked('FOLD_EVIDENCE_MISMATCH');
   for(let j=0;j<f.validationDates.length;j++){
    const v=e.returns[j];
    if(v?.date!==f.validationDates[j]||typeof v.netReturn!=='number'||!Number.isFinite(v.netReturn)||v.netReturn<=-1||v.netReturn>10)
     return blocked('VALIDATION_RETURN_MISMATCH');
    nav*=1+v.netReturn;
    if(!Number.isFinite(nav)||nav<=0)return blocked('NUMERIC_RANGE');
    peak=Math.max(peak,nav);mdd=Math.max(mdd,1-nav/peak);
   }
  }
  metrics.push({method:c.method,netReturn:nav-1,maxDrawdown:mdd,eligible:mdd*10000<=p.maxDrawdownBps+1e-8});
 }
 const eligible=metrics.filter(m=>m.eligible).sort((a,b)=>b.netReturn-a.netReturn||a.maxDrawdown-b.maxDrawdown||a.method.localeCompare(b.method));
 return {status:'VALIDATION_EVIDENCE_COMPARISON',planSha256:plan.planSha256,metrics,
  selectedResearchMethod:eligible[0]?.method??null,holdoutEvaluated:false,
  selectionRule:'MAX_NET_RETURN_SUBJECT_TO_DRAWDOWN_CAP',researchOnly:true,modelRelease:'BLOCKED',tradeAuthorized:false};
}
