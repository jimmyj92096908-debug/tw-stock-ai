// Candidate only. No broker connection, no order placement, no production adapter.
import {createHash} from 'node:crypto';
import {roundTrip,stockBreakEven2026} from './kgi-trade-cost.mjs';
import {isAlertCommand,parseAlert,ALERT_HELP,formatRules,planAlerts,formatAlertPreview} from './private-alerts.mjs';
const hash=s=>createHash('sha256').update(s).digest('hex');
const MAX=1000000000000n; // scaled NT dollars (1/10000); max per-share/cash field NT$100m
const EXCLUDED=new Set(['1589','1808']);
const HELP='持股設定 上市 2330 1000 500（股數、未含手續費的每股平均成交成本）\n持股刪除 上市 2330\n現金設定 100000\n持股／資產配置／風險\n僅登記或更新帳面持股，不會買賣股票。';
const PREFIX=/^(持股設定|持股刪除|現金設定|持股|我的持股|資產配置|風險|投資組合)(?:\s|$)/u;
export function isPortfolioCommand(text){
 return isAlertCommand(text)||(typeof text==='string'&&PREFIX.test(text.normalize('NFKC').trim()));
}
function scaled(s){
 if(typeof s!=='string'||!/^\d{1,9}(?:\.\d{1,4})?$/u.test(s))return null;
 const [a,b='']=s.split('.');
 const x=BigInt(a)*10000n+BigInt(b.padEnd(4,'0'));
 return x<=MAX?x:null;
}
function market(s){return ({上市:'twse',上櫃:'tpex',twse:'twse',tpex:'tpex'})[s]||null}
function validCode(s){return /^[1-9][0-9]{3}$/u.test(s)&&!EXCLUDED.has(s)}
export function parsePortfolio(text){
 if(!isPortfolioCommand(text))return null;
 const parts=text.normalize('NFKC').trim().split(/\s+/u);
 const [op,m,code,qty,cost]=parts;
 if(parts.length===1&&['持股','我的持股','資產配置','風險','投資組合'].includes(op))return {kind:'read'};
 if(op==='持股設定'&&parts.length===5&&market(m)&&validCode(code)&&/^[1-9]\d{0,6}$/u.test(qty)){
  const x=scaled(cost);
  if(x!==null&&x>0n)return {kind:'set',market:market(m),code,shares:Number(qty),cost:x.toString()};
 }
 if(op==='持股刪除'&&parts.length===3&&market(m)&&/^[1-9][0-9]{3}$/u.test(code))
  return {kind:'delete',market:market(m),code};
 if(op==='現金設定'&&parts.length===2){
  const x=scaled(m);if(x!==null)return {kind:'cash',cash:x.toString()};
 }
 return {kind:'invalid'};
}
export function ownerScope(enabled,owner,user){
 return enabled===true&&typeof owner==='string'&&/^U[0-9a-f]{32}$/u.test(owner)&&owner===user?hash('portfolio-owner:'+owner):null;
}
function money(v){
 const sign=v<0n?'-':'';const x=v<0n?-v:v;
 const cents=(x+50n)/100n;
 return sign+(cents/100n).toLocaleString('en-US')+'.'+String(cents%100n).padStart(2,'0');
}
function pct(a,b){
 if(b<=0n)return '—';
 const sign=a<0n?'-':'';const abs=a<0n?-a:a;
 const n=(abs*10000n+b/2n)/b;
 return sign+String(n/100n)+'.'+String(n%100n).padStart(2,'0')+'%';
}
export function portfolioReport(snapshot,quotes){
 if(!snapshot||!Array.isArray(snapshot.holdings)||snapshot.holdings.length>50)throw Error('Invalid portfolio');
 const cash=snapshot.cash==null?null:BigInt(snapshot.cash);
 if(cash!==null&&cash<0n)throw Error('Invalid cash');
 const date=quotes?.date;
 const dayOk=typeof date==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(date);
 const entries=quotes?.prices instanceof Map?quotes.prices:new Map();
 const lines=['私人投資組合｜帳面登記','行情資料日：'+(dayOk?date:'尚無'), '現金：'+(cash===null?'尚未設定':'NT$'+money(cash))];
 let value=0n,basis=0n,missing=0,max=0n,buyFees=0n,sellFees=0n,sellTax=0n,net=0n,netLossCount=0;
 const evaluated=[],seen=new Set();
 for(const h of snapshot.holdings){
  const k=h.market+':'+h.code;
  if(seen.has(k)||!['twse','tpex'].includes(h.market)||!/^[1-9][0-9]{3}$/u.test(h.code)||!Number.isSafeInteger(h.shares)||h.shares<1||h.shares>9999999)throw Error('Invalid holding');
  seen.add(k);
  const cost=BigInt(h.cost);
  if(cost<=0n||cost>MAX)throw Error('Invalid cost');
  const b=cost*BigInt(h.shares);basis+=b;
  const quote=entries.get(k),p=dayOk&&quote?.date===date?scaled(quote.close):null;
  if(p===null||p<=0n){missing++;evaluated.push({h,v:null,b});continue}
  const v=p*BigInt(h.shares);value+=v;if(v>max)max=v;
  // No actual historical order history: estimate one entry/exit per lot type.
  const r=roundTrip({buyPrice:cost,sellPrice:p,shares:h.shares,discountBps:10000,product:'stock'});
  buyFees+=r.buy.fee;sellFees+=r.sell.fee;sellTax+=r.sell.tax;net+=r.netProfit;
  if(r.netProfit<0n)netLossCount++;
  // This grid is valid only before the announced 2027-07-05 change.
  const be=date<'2027-07-05'?stockBreakEven2026(cost,h.shares):null;
  evaluated.push({h,v,b,r,be});
 }
 const complete=missing===0&&cash!==null;
 const total=complete?cash+value:null;
 for(const {h,v,b,r,be} of evaluated.slice(0,20)){
  lines.push(h.code+' '+(h.market==='twse'?'上市':'上櫃')+' '+h.shares+'股｜成本 NT$'+money(b)+
   (v===null?'｜缺同日行情':'｜未實現價差 NT$'+money(v-b)+(total!==null?'｜占總資產 '+pct(v,total):'')));
  if(r)lines.push('  估計淨損益 NT$'+money(r.netProfit)+'（'+pct(r.netProfit,r.buy.cash)+'）｜兩平參考 '+(be===null?'尚無':money(be)));
 }
 if(evaluated.length>20)lines.push('其餘 '+(evaluated.length-20)+' 檔已納入合計，未逐檔顯示。');
 if(!evaluated.length)lines.push('尚未登記持股。');
 lines.push('持股成本合計 NT$'+money(basis));
 if(missing===0){
  lines.push('股票市值 NT$'+money(value),'未實現價差 NT$'+money(value-basis),
   '凱基牌告原價試算｜不打折',
   '估計買進手續費 NT$'+money(buyFees),'估計賣出手續費 NT$'+money(sellFees),
   '估計賣出證交稅 NT$'+money(sellTax),'估計扣費淨損益 NT$'+money(net),
   '估計股票清算淨額 NT$'+money(value-sellFees-sellTax),
   '估計扣費淨報酬率 '+pct(net,basis+buyFees),'扣費後虧損持股 '+netLossCount+' 檔（非停損指令）');
 }
 else lines.push('缺少同日行情 '+missing+' 檔；不顯示完整市值、損益或配置比例。');
 if(complete){
  lines.push('總資產 NT$'+money(total),'現金占比 '+pct(cash,total),'最大單股曝險 '+pct(max,total));
  if(total>0n&&max*100n>total*30n)lines.push('集中度觀察：單股占總資產超過 30%（示範警戒值，非交易指令）。');
 }else lines.push('現金或行情不足，總資產及集中度不可計算。');
 lines.push('費稅以一般股票、整零股各一筆、未含費平均成交成本及整元向上取整估計；實際依凱基對帳單。','兩平參考採2026-11-30普通股升降單位；未驗證2027-07-05後實施結果，不代表可成交。','市值與現金不重複扣除歷史買進費；未計股息、已實現損益、滑價；非即時報價。','不會自動下單；未核准 AI 預測不使用。');
 return lines.join('\n');
}
export async function runPortfolio({text,scope,eventId,store,loadQuotes,eligible}){
 if(!/^[a-f0-9]{64}$/u.test(scope||'')||!store)return '私人持股功能尚未啟用。';
 if(isAlertCommand(text)){
  const a=parseAlert(text);
  if(a.kind==='invalid')return ALERT_HELP;
  if(typeof store.readAlerts!=='function')return '提醒功能尚未啟用。';
  if(a.kind==='alert_list')return formatRules(await store.readAlerts(scope));
  if(a.kind==='alert_preview'){
   const rules=await store.readAlerts(scope),snapshot=await store.read(scope);
   const keys=[...new Map([...snapshot.holdings,...rules].map(h=>[h.market+':'+h.code,{market:h.market,code:h.code}])).values()];
   const quotes=await loadQuotes(keys);
   return formatAlertPreview(planAlerts({scope,rules,holdings:snapshot.holdings,quotes,expectedTradeDate:quotes?.expectedTradeDate}));
  }
  if(a.kind==='alert_set'&&!(await eligible(a.market,a.code)))return '股票未通過現行官方名單驗證，未設定提醒。';
  const result=await store.apply(scope,eventId,a);
  return result==='duplicate'?'此筆提醒設定已處理。':'提醒設定已更新；目前僅供預覽，未啟用自動推播。';
 }
 const cmd=parsePortfolio(text);
 if(!cmd||cmd.kind==='invalid')return HELP;
 if(cmd.kind==='read') {
  const snapshot=await store.read(scope);
  return portfolioReport(snapshot,await loadQuotes(snapshot.holdings));
 }
 if(cmd.kind==='set'&&!(await eligible(cmd.market,cmd.code)))return '股票未通過現行官方名單驗證，未修改持股。';
 const result=await store.apply(scope,eventId,cmd);
 return result==='duplicate'?'此筆登記已處理，沒有重複修改。':'帳面資料已更新；輸入「持股」查詢。沒有執行任何交易。';
}
