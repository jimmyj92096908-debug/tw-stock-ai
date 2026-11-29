import test from 'node:test';
import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import pg from 'pg';
import {parsePortfolio,ownerScope,portfolioReport,runPortfolio} from '../private-portfolio.mjs';
import {createPortfolioStore} from '../private-portfolio-store.mjs';
import {createSingleAccountCandidate} from '../single-account-candidate.mjs';
import {createSingleAccountGateway} from '../single-account-gateway.mjs';
const owner='U'+'a'.repeat(32),scope=ownerScope(true,owner,owner),other='b'.repeat(64);
test('strict snapshot commands, exact money, no trade commands',()=>{
 assert.deepEqual(parsePortfolio('持股設定 上市 2330 1000 500.1234'),{kind:'set',market:'twse',code:'2330',shares:1000,cost:'5001234'});
 for(const text of ['持股設定 上市 1589 1 1','持股設定 上市 2330 0 1','現金設定 -1','現金設定 1e6','現金設定 1.00001'])assert.equal(parsePortfolio(text).kind,'invalid');
 assert.equal(parsePortfolio('買進 2330 1000'),null);
 assert.equal(ownerScope(true,owner,'U-other'),null);
});
test('portfolio exact valuation, exposure and missing data',()=>{
 const s={cash:'5000000000',holdings:[{market:'twse',code:'2330',shares:1000,cost:'4000000'}]};
 const q={date:'2026-11-19',prices:new Map([['twse:2330',{date:'2026-11-19',close:'500'}]])};
 const msg=portfolioReport(s,q);
 assert.match(msg,/總資產 NT\$1,000,000.00/);
 assert.match(msg,/未實現價差 NT\$100,000.00/);
 assert.match(msg,/最大單股曝險 50.00%/);
 assert.match(msg,/30%/);
 const partial=portfolioReport(s,{...q,prices:new Map()});
 assert.match(partial,/缺少同日行情 1/);
 assert.doesNotMatch(partial,/總資產 NT\$/);
 assert.doesNotMatch(portfolioReport({...s,cash:null},q),/總資產 NT\$/);
});
test('reserved commands never log or relay private text, owner only',async()=>{
 const sent=[],applied=[],relayed=[];
 const store={recordInbound:async()=>{throw Error('private inbound leaked')},claimReply:async()=>({acquired:true,attemptKey:'fake'}),completeReply:async()=>{},failReply:async()=>{}};
 const handler=createSingleAccountCandidate({query:async()=>{throw Error('unexpected query')},store,sendReply:async(...a)=>sent.push(a),channelSecret:'fake',portfolioEnabled:true,portfolioOwner:owner,portfolioStore:{apply:async(...a)=>{applied.push(a);return 'applied'}},portfolioEligible:async()=>true,portfolioQuotes:async()=>({})});
 const gateway=createSingleAccountGateway({channelSecret:'fake',stockHandler:handler,forwardLegacy:async(...a)=>{relayed.push(a);return {status:200}}});
 const req=(user,type='user')=>{
  const body=JSON.stringify({events:[{type:'message',source:{type,userId:user},webhookEventId:'test',replyToken:'fake',message:{type:'text',text:'現金設定 100000'}}]});
  return new Request('https://test.invalid/webhook',{method:'POST',body,headers:{'x-line-signature':createHmac('sha256','fake').update(body).digest('base64')}});
 };
 for(const [u,t] of [['U-other','user'],[owner,'group'],[owner,'user']])assert.equal((await gateway(req(u,t))).status,200);
 assert.equal(relayed.length,0);assert.equal(applied.length,1);assert.equal(applied[0][0],scope);assert.equal(sent.length,1);
});
test('official eligibility required before writing',async()=>{
 const msg=await runPortfolio({text:'持股設定 上市 2330 100 50',scope,eventId:'x',store:{apply:async()=>{throw Error('unexpected mutation')}},eligible:async()=>false});
 assert.match(msg,/未修改/);
});
const url=process.env.LINE_MARKET_TEST_URL;
test('disposable PostgreSQL portfolio persistence, replay, isolation, delete',{skip:!url},async()=>{
 const u=new URL(url);assert.equal(u.hostname,'127.0.0.1');assert.equal(u.pathname,'/line_test');
 const pool=new pg.Pool({connectionString:url});
 try{
  await pool.query(await readFile(new URL('../../sql/line_private_portfolio.sql',import.meta.url),'utf8'));
  const s=createPortfolioStore(()=>pool.connect());
  const cmd=parsePortfolio('持股設定 上市 2330 1000 400');
  assert.equal(await s.apply(scope,'one',cmd),'applied');
  assert.equal(await s.apply(scope,'one',cmd),'duplicate');
  await assert.rejects(s.apply(scope,'one',{...cmd,shares:1}),/mismatch/);
  await s.apply(scope,'two',parsePortfolio('現金設定 500000'));
  assert.deepEqual(await s.read(scope),{cash:'5000000000',holdings:[{market:'twse',code:'2330',shares:1000,cost:'4000000'}]});
  assert.deepEqual(await s.read(other),{cash:null,holdings:[]});
  await s.apply(scope,'three',parsePortfolio('持股刪除 上市 2330'));
  assert.equal((await s.read(scope)).holdings.length,0);
 }finally{await pool.end()}
});
