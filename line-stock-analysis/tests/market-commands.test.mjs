import test from 'node:test';
import assert from 'node:assert/strict';
import {parseStockCode,buildReplyText} from '../handler.mjs';
import {isStockCommandEvent} from '../single-account-gateway.mjs';
import {planLineEvent} from '../legacy-compatibility.mjs';
import {isApprovedStockReadQuery} from '../single-account-entry.mjs';
import {MARKET_SQL,STRATEGY_SQL,formatMarket,formatStrategy} from '../market-commands.mjs';
import pg from 'pg';
test('exact private commands route consistently',()=>{
 const event=text=>({type:'message',source:{type:'user',userId:'U-fake'},webhookEventId:'fake',replyToken:'fake',message:{type:'text',text}});
 for(const text of ['市場趨勢','今日選股','短線','波段','長線','功能選單']){
  assert.equal(isStockCommandEvent(event(text)),true);assert.equal(planLineEvent(event(text)).route,'stock');
 }
 assert.equal(isStockCommandEvent(event('你好')),false);
 assert.equal(isStockCommandEvent({...event('短線'),source:{type:'group',userId:'U-fake'}}),false);
 assert.equal(parseStockCode('1589').kind,'excluded');
});
test('approved SQL and bound strategies',async()=>{
 assert.equal(isApprovedStockReadQuery(MARKET_SQL),true);
 assert.equal(isApprovedStockReadQuery(STRATEGY_SQL),true);
 assert.equal(isApprovedStockReadQuery(STRATEGY_SQL+';'),false);
 for(const [text,key] of [['短線','short'],['波段','swing'],['長線','long'],['今日選股','total']]){
  const msg=await buildReplyText(text,async(sql,params)=>{
   assert.equal(sql,STRATEGY_SQL);assert.deepEqual(params,[key]);
   return {rows:[{stock_id:'2330',stock_name:'測試',score:80,score_date:'2026-11-19'}]};
  });assert.match(msg,/非正式 AI 預測/);
 }
 assert.match(await buildReplyText('市場趨勢',async(sql,p)=>{assert.equal(sql,MARKET_SQL);assert.deepEqual(p,[]);return {rows:[]}}),/尚無/);
});
test('invalid coverage and excluded score fail closed',()=>{
 const r={market:'twse',trade_date:'2026-11-19',eligible:5,priced:4,up:2,down:1,flat:0};
 assert.match(formatMarket([r]),/漲跌不明 1/);
 assert.match(formatMarket([{...r,up:6}]),/未通過/);
 assert.match(formatStrategy([{stock_id:'1589',score:100,score_date:'2026-11-19'}],'total'),/未通過/);
});
const url=process.env.LINE_MARKET_TEST_URL;
test('isolated PostgreSQL market and strategy query',{skip:!url},async()=>{
 const u=new URL(url);assert.equal(u.hostname,'127.0.0.1');assert.equal(u.pathname,'/line_test');
 const db=new pg.Client({connectionString:url});await db.connect();
 try{
  await db.query("CREATE TEMP TABLE official_issuer_weekly_snapshots(observed_at timestamptz,snapshot jsonb); CREATE TEMP TABLE official_issuer_snapshot_corrections(LIKE official_issuer_weekly_snapshots); CREATE TEMP TABLE daily_prices(market text,stock_id text,trade_date date,close numeric,price_change numeric); CREATE TEMP TABLE stock_master(market text,stock_id text,stock_name text); CREATE TEMP TABLE daily_composite_scores(market text,stock_id text,as_of_date date,total_score numeric,short_term_score numeric,swing_score numeric,long_term_score numeric)");
  await db.query("INSERT INTO official_issuer_weekly_snapshots VALUES(now(),$1)",[JSON.stringify({records:['2330','2317','1589','1808','9999'].map(stock_id=>({market:'twse',stock_id}))})]);
  await db.query("INSERT INTO daily_prices VALUES ('twse','2330',current_date-1,100,2),('twse','2317',current_date-1,90,NULL),('twse','1589',current_date-1,50,4),('twse','1808',current_date-1,50,4),('twse','8888',current_date-1,50,4),('twse','9999',current_date-2,50,-1); INSERT INTO stock_master SELECT DISTINCT market,stock_id,stock_id FROM daily_prices; INSERT INTO daily_composite_scores SELECT market,stock_id,trade_date,80,CASE WHEN stock_id='2317' THEN 99 ELSE 50 END,70,60 FROM daily_prices");
  const temp=s=>s.replaceAll('public.','pg_temp.');
  const a=(await db.query(temp(MARKET_SQL))).rows[0];
  assert.deepEqual([a.eligible,a.priced,a.up,a.down,a.flat],[3,2,1,0,0]);
  assert.deepEqual((await db.query(temp(STRATEGY_SQL),['short'])).rows.map(x=>x.stock_id),['2317','2330']);
  await db.query("UPDATE official_issuer_weekly_snapshots SET observed_at=now()-interval '15 days'");
  assert.equal((await db.query(temp(MARKET_SQL))).rows.length,0);
 }finally{await db.end()}
});
