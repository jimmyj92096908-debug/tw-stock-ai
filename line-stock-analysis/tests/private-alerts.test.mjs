import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import pg from 'pg';
import {parseAlert,planAlerts,formatAlertPreview} from '../private-alerts.mjs';
import {isPortfolioCommand,runPortfolio} from '../private-portfolio.mjs';
import {createPortfolioStore} from '../private-portfolio-store.mjs';
const scope='c'.repeat(64),other='d'.repeat(64),day='2026-11-30';
const rule=(k,v)=>parseAlert('提醒設定 上市 2330 '+k+' '+v);
const holding={market:'twse',code:'2330',cost:'1000000',shares:1000};
const q=(close)=>({date:day,verified:true,expectedTradeDate:day,prices:new Map([['twse:2330',{date:day,close,ordinaryStockVerified:true}]])});
const plan=(rules,quotes=q('100'),holdings=[holding])=>planAlerts({scope,rules,holdings,quotes,expectedTradeDate:day});
test('strict alert commands are private reserved commands',()=>{
 assert.equal(isPortfolioCommand('提醒設定 上市 2330 停損 5'),true);
 assert.deepEqual(rule('停損','0.5'),{kind:'alert_set',market:'twse',code:'2330',ruleKind:'loss',threshold:'50'});
 for(const x of ['提醒設定 上市 1589 上 100','提醒設定 上市 2330 停損 -1','提醒設定 上市 2330 停利 100.01','提醒設定 上市 2330 上 0','提醒設定 constructor 2330 上 1'])assert.equal(parseAlert(x).kind,'invalid');
});
test('net loss at unchanged price; profit threshold is fee-adjusted',()=>{
 assert.equal(plan([rule('停損','0.5')]).events.length,1);
 assert.equal(plan([rule('停損','1')]).events.length,0);
 assert.equal(plan([rule('停利','10')],q('110')).events.length,0);
 assert.equal(plan([rule('停利','9')],q('110')).events.length,1);
 assert.equal(plan([rule('上','100'),rule('下','100')]).events.length,2);
});
test('stale, unverified, missing or unsupported inputs block triggers',()=>{
 const r=[rule('上','90')];
 assert.equal(plan(r,{...q('100'),verified:false}).status,'BLOCKED_UNVERIFIED_SESSION');
 assert.equal(plan(r,{...q('100'),date:'2026-11-27'}).events.length,0);
 assert.equal(plan(r,{...q('100'),prices:new Map()}).skipped,1);
 assert.equal(plan([rule('停損','1')],q('90'),[]).skipped,1);
 assert.throws(()=>plan([r[0],r[0]]));
});
test('candidate event id stable for rule and date even if threshold changes',()=>{
 const a=plan([rule('上','90')]).events[0],b=plan([rule('上','95')]).events[0];
 assert.equal(a.eventId,b.eventId);
 assert.match(formatAlertPreview(plan([rule('上','90')])),/未推播/);
});
test('preview uses verified adapter contract and never sends',async()=>{
 const result=await runPortfolio({text:'風險提醒',scope,eventId:'fake',store:{readAlerts:async()=>[rule('上','90')],read:async()=>({holdings:[]})},loadQuotes:async()=>q('100')});
 assert.match(result,/符合條件 1 項/);
});
const url=process.env.LINE_MARKET_TEST_URL;
test('isolated PostgreSQL alert settings are owner-scoped and replay-safe',{skip:!url},async()=>{
 const u=new URL(url);assert.equal(u.hostname,'127.0.0.1');assert.equal(u.pathname,'/line_test');
 const pool=new pg.Pool({connectionString:url});
 try{
  for(const f of ['line_private_portfolio.sql','line_private_alert_rule.sql'])await pool.query(await readFile(new URL('../../sql/'+f,import.meta.url),'utf8'));
  const store=createPortfolioStore(()=>pool.connect());
  const r=rule('停損','5');
  assert.equal(await store.apply(scope,'alert-1',r),'applied');
  assert.equal(await store.apply(scope,'alert-1',r),'duplicate');
  assert.deepEqual(await store.readAlerts(scope),[{market:'twse',code:'2330',ruleKind:'loss',threshold:'500'}]);
  assert.deepEqual(await store.readAlerts(other),[]);
  await assert.rejects(store.apply(scope,'alert-1',rule('停損','6')),/mismatch/);
  await store.apply(scope,'alert-2',parseAlert('提醒刪除 上市 2330 停損'));
  assert.deepEqual(await store.readAlerts(scope),[]);
 }finally{await pool.end()}
});
