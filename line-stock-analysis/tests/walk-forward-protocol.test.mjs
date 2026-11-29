import test from 'node:test';
import assert from 'node:assert/strict';
import {buildWalkForwardPlan,auditFoldTraining,compareValidationEvidence} from '../walk-forward-protocol.mjs';
const sessions=Array.from({length:180},(_,i)=>new Date(Date.UTC(2026,0,1+i)).toISOString().slice(0,10));
const input={sessions,calendarCoverageVerified:true,policy:{researchPolicyConfirmed:true,trainSessions:60,validationSessions:10,holdoutSessions:20,labelHorizonSessions:5,embargoSessions:2,minFolds:2}};
const hash='a'.repeat(64);
test('chronological non-overlapping validation, label purge, untouched holdout',()=>{
 const p=buildWalkForwardPlan(input);
 assert.equal(p.status,'RESEARCH_PLAN');assert.equal(p.folds.length,8);
 for(const f of p.folds){
  assert.equal(f.trainDates.length,60);
  assert.ok(f.trainLabelEnd<f.validationStart);
  assert.ok(f.validationEnd<p.holdoutStart);
  assert.equal(sessions.indexOf(f.validationStart)-sessions.indexOf(f.trainLabelEnd),3);
 }
 assert.equal(new Set(p.folds.flatMap(f=>f.validationDates)).size,80);
 assert.equal(p.holdoutDates.length,20);assert.equal(p.modelRelease,'BLOCKED');
 assert.equal(buildWalkForwardPlan(input).planSha256,p.planSha256);
});
test('calendar errors and insufficient windows fail closed',()=>{
 assert.equal(buildWalkForwardPlan({...input,calendarCoverageVerified:false}).status,'BLOCKED');
 assert.equal(buildWalkForwardPlan({...input,sessions:sessions.slice(0,80)}).reason,'INSUFFICIENT_FOLDS');
 assert.equal(buildWalkForwardPlan({...input,sessions:[...sessions].reverse()}).status,'BLOCKED');
});
test('training features and labels must respect as-of chronology',()=>{
 const p=buildWalkForwardPlan(input),f=p.folds[0],d=f.trainEnd;
 const row={id:'r1',signalDate:d,featureAvailableDate:d,labelEndDate:f.trainLabelEnd,labelAvailableDate:f.trainLabelEnd,
 featureAvailabilityVerified:true,labelAvailabilityVerified:true,featureEvidenceSha256:hash,labelEvidenceSha256:hash};
 const run=rows=>auditFoldTraining({planInput:input,foldId:1,rows});
 assert.equal(run([row]).status,'TRAINING_CHRONOLOGY_PASS');
 for(const patch of [{featureAvailableDate:f.validationStart},{labelAvailableDate:f.validationStart},{signalDate:f.validationStart},{labelEndDate:d},{featureAvailabilityVerified:false},{labelEvidenceSha256:'bad'}])
  assert.equal(run([{...row,...patch}]).status,'BLOCKED');
 assert.equal(run([row,row]).status,'BLOCKED');
});
const selectionPolicy={researchPolicyConfirmed:true,maxDrawdownBps:1000,registeredMethods:['EQUAL_WEIGHT','EQUAL_RISK_CONTRIBUTION']};
function candidate(method,fn){
 const p=buildWalkForwardPlan(input);
 return {method,planSha256:p.planSha256,fullKgiFeesVerified:true,executionLagVerified:true,pointInTimeVerified:true,continuousPortfolioVerified:true,strategyConfigSha256:hash,
 folds:p.folds.map(f=>({id:f.id,trainingAuditSha256:hash,executionEvidenceSha256:hash,returns:f.validationDates.map((date,i)=>({date,netReturn:fn(i)}))}))};
}
test('select only validation results satisfying drawdown, no holdout evaluated',()=>{
 const a=candidate('EQUAL_WEIGHT',()=>.001),b=candidate('EQUAL_RISK_CONTRIBUTION',i=>i===0?-.2:.05);
 const r=compareValidationEvidence({planInput:input,candidates:[a,b],selectionPolicy});
 assert.equal(r.status,'VALIDATION_EVIDENCE_COMPARISON');assert.equal(r.selectedResearchMethod,'EQUAL_WEIGHT');
 assert.equal(r.metrics[1].eligible,false);assert.equal(r.holdoutEvaluated,false);
 assert.equal(r.modelRelease,'BLOCKED');
});
test('missing candidate, future return, fee or execution evidence blocks',()=>{
 const a=candidate('EQUAL_WEIGHT',()=>.001),b=candidate('EQUAL_RISK_CONTRIBUTION',()=>.002);
 const run=candidates=>compareValidationEvidence({planInput:input,candidates,selectionPolicy});
 assert.equal(run([a]).status,'BLOCKED');
 assert.equal(run([a,{...b,fullKgiFeesVerified:false}]).status,'BLOCKED');
 assert.equal(run([a,{...b,executionLagVerified:false}]).status,'BLOCKED');
 b.folds[0].returns[0].date=buildWalkForwardPlan(input).holdoutStart;
 assert.equal(run([a,b]).reason,'VALIDATION_RETURN_MISMATCH');
});
