import test from 'node:test';
import assert from 'node:assert/strict';
import {replayTradeLedger,markTradeLedger} from '../private-trade-ledger.mjs';
const day='2026-11-30',stock={market:'twse',code:'2330',ordinaryStockVerified:true};
const deposit={seq:1,id:'deposit',date:'2026-11-20',kind:'deposit',amount:'5000000000'};
const buy={...stock,seq:2,id:'buy',date:'2026-11-23',kind:'buy',shares:1000,price:'1000000'};
const add={...stock,seq:3,id:'add',date:'2026-11-24',kind:'buy',shares:1000,price:'1200000'};
const sell={...stock,seq:4,id:'sell',date:day,kind:'sell',shares:1000,price:'1300000'};
const replay=(events,extra={})=>replayTradeLedger({mode:'paper',events,asOfDate:day,coverageVerified:true,corporateActionsAbsentVerified:true,...extra});
test('multiple buys, weighted fee-inclusive basis, partial sale and cash conservation',()=>{
 const r=replay([deposit,buy,add,sell]);
 assert.equal(r.realizedNet,'194660000');
 assert.equal(r.remainingBasis,'1101570000');
 assert.equal(r.cash,'4093090000');
 assert.equal(r.holdings[0].shares,'1000');
 assert.equal(r.fees,'5000000');assert.equal(r.taxes,'3900000');
 assert.equal(r.estimatedCosts,true);assert.equal(r.tradeAuthorized,false);
 const end=replay([deposit,buy,add,sell,{...sell,seq:5,id:'sell2'}]);
 assert.equal(end.holdings.length,0);assert.equal(end.remainingBasis,'0');
 assert.equal(BigInt(end.cash)-5000000000n,BigInt(end.realizedNet));
});
test('deposits and withdrawals are not profits',()=>{
 const r=replay([deposit,{seq:2,id:'withdraw',date:day,kind:'withdraw',amount:'100000000'}]);
 assert.equal(r.realizedNet,'0');assert.equal(r.cash,'4900000000');assert.equal(r.netExternalContributions,r.cash);
});
test('reject replay duplicates, oversell, insufficient cash, unverified actions and invalid order',()=>{
 for(const [events,extra] of [
 [[deposit,buy,{...add,id:'buy'}],{}],
 [[deposit,buy,{...sell,seq:3,shares:1001}],{}],
 [[{...deposit,amount:'10000'},buy],{}],
 [[deposit,buy],{corporateActionsAbsentVerified:false}],
 [[deposit,buy],{coverageVerified:false}],
 [[deposit,{...buy,date:'2026-11-19'}],{}],
 [[deposit,{...buy,fee:'1'}],{}],
 [[deposit,{...buy,ordinaryStockVerified:false}],{}]
 ])assert.throws(()=>replay(events,extra));
});
test('actual verified statement rows keep exact charges, never mix estimates',()=>{
 const rows=[deposit,{...buy,fee:'1420000',tax:'0'},{...sell,seq:3,fee:'1850000',tax:'3900000'}].map((e,i)=>({...e,statementRowVerified:true,statementRowSha256:String(i+1).repeat(64)}));
 const r=replay(rows,{mode:'statement'});
 assert.equal(r.estimatedCosts,false);assert.equal(r.realizedNet,'292830000');
 assert.throws(()=>replay(rows));
 assert.throws(()=>replay(rows.map((e,i)=>i===1?{...e,statementRowVerified:false}:e),{mode:'statement'}));
 assert.throws(()=>replay(rows.map((e,i)=>i===1?{...e,statementRowSha256:rows[0].statementRowSha256}:e),{mode:'statement'}));
});
test('valuation separates gross NAV and estimated liquidation, missing data blocks',()=>{
 const r=replay([deposit,buy,add,sell]);
 const q={date:day,verified:true,prices:new Map([['twse:2330',{date:day,ordinaryStockVerified:true,price:'1300000'}]])};
 const v=markTradeLedger(r,q);
 assert.equal(v.status,'RESEARCH_VALUATION');
 assert.equal(v.estimatedExitCostsAmount,'5760000');
 assert.equal(BigInt(v.totalEstimatedNetProfit),BigInt(v.liquidationAssets)-BigInt(r.netExternalContributions));
 assert.equal(markTradeLedger(r,{...q,prices:new Map()}).status,'BLOCKED_MISSING_QUOTE');
 assert.equal(markTradeLedger(r,{...q,date:'2026-11-27'}).status,'BLOCKED_UNVERIFIED_VALUATION');
});
test('fractional weighted basis allocation conserves every unit after liquidation',()=>{
 const r=replay([deposit,{...buy,shares:3,price:'1000001'},{...add,shares:2,price:'1000002'},
 {...sell,shares:1},{...sell,seq:5,id:'s2',shares:2},{...sell,seq:6,id:'s3',shares:2}]);
 assert.equal(r.remainingBasis,'0');assert.equal(r.holdings.length,0);
 assert.equal(BigInt(r.cash)-BigInt(r.netExternalContributions),BigInt(r.realizedNet));
});
