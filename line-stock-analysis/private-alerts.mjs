// Offline alert planning only: no API, orders, scheduling, or delivery writes.
import {createHash} from 'node:crypto';
import {roundTrip} from './kgi-trade-cost.mjs';
const kinds=new Set(['above','below','profit','loss']);
const hash=s=>createHash('sha256').update(s).digest('hex');
const max=1000000000000n;
const dateOk=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(s)&&Number.isFinite(Date.parse(s+'T00:00:00Z'))&&new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;
function fixed(s,digits,limit){
 if(typeof s!=='string'||!/^\d{1,9}(?:\.\d{1,4})?$/u.test(s))return null;
 const [a,b='']=s.split('.');
 if(b.length>digits)return null;
 const x=BigInt(a)*10n**BigInt(digits)+BigInt(b.padEnd(digits,'0'));
 return x>0n&&x<=limit?x:null;
}
const markets=new Map([['上市','twse'],['上櫃','tpex'],['twse','twse'],['tpex','tpex']]);
const names=new Map([['上','above'],['下','below'],['停利','profit'],['停損','loss']]);
const label={above:'收盤到價（以上）',below:'收盤到價（以下）',profit:'淨報酬停利觀察',loss:'淨報酬停損觀察'};
const codeOk=s=>typeof s==='string'&&/^[1-9][0-9]{3}$/u.test(s)&&!['1589','1808'].includes(s);
export function isAlertCommand(text){
 return typeof text==='string'&&/^(提醒設定|提醒刪除|提醒清單|風險提醒)(?:\s|$)/u.test(text.normalize('NFKC').trim());
}
export function parseAlert(text){
 if(!isAlertCommand(text))return null;
 const a=text.normalize('NFKC').trim().split(/\s+/u),[op,m,code,k,v]=a;
 if(a.length===1&&op==='提醒清單')return {kind:'alert_list'};
 if(a.length===1&&op==='風險提醒')return {kind:'alert_preview'};
 const market=markets.get(m),ruleKind=names.get(k);
 if(market&&codeOk(code)&&ruleKind){
  if(op==='提醒刪除'&&a.length===4)return {kind:'alert_delete',market,code,ruleKind};
  if(op==='提醒設定'&&a.length===5){
   const price=ruleKind==='above'||ruleKind==='below';
   const threshold=fixed(v,price?4:2,price?max:10000n);
   if(threshold!==null)return {kind:'alert_set',market,code,ruleKind,threshold:String(threshold)};
  }
 }
 return {kind:'invalid'};
}
export const ALERT_HELP='提醒設定 上市 2330 上 1000\n提醒設定 上市 2330 下 900\n提醒設定 上市 2330 停利 10\n提醒設定 上市 2330 停損 5\n提醒刪除 上市 2330 上\n提醒清單／風險提醒\n價格為元；停利停損為扣費後百分比（正數，最多100%）。僅收盤觀察，不會下單。';
export function validRule(r){
 if(!r||!['twse','tpex'].includes(r.market)||!codeOk(r.code)||!kinds.has(r.ruleKind)||typeof r.threshold!=='string'||!/^[1-9]\d{0,12}$/u.test(r.threshold))return false;
 const t=BigInt(r.threshold);
 return t<=(['above','below'].includes(r.ruleKind)?max:10000n);
}
function decimal(n,digits){
 const sign=n<0n?'-':'',a=n<0n?-n:n,base=10n**BigInt(digits);
 return sign+String(a/base)+'.'+String(a%base).padStart(digits,'0');
}
export function formatRules(rules){
 if(!Array.isArray(rules)||rules.length>100||!rules.every(validRule))throw Error('Invalid alert rules');
 return ['私人提醒設定（尚未啟用自動推播）',...rules.map(r=>r.code+' '+(r.market==='twse'?'上市':'上櫃')+' '+label[r.ruleKind]+' '+decimal(BigInt(r.threshold),['above','below'].includes(r.ruleKind)?4:2)+(['above','below'].includes(r.ruleKind)?'元':'%')),rules.length?'':'尚無提醒設定。'].filter(Boolean).join('\n');
}
export function planAlerts({scope,rules,holdings,quotes,expectedTradeDate}){
 if(!/^[a-f0-9]{64}$/u.test(scope||'')||!Array.isArray(rules)||rules.length>100||!rules.every(validRule)||!Array.isArray(holdings)||holdings.length>50)throw Error('Invalid alert input');
 // A trusted adapter must independently establish the expected completed
 // session and verify official source and ordinary-stock classification.
 if(!dateOk(expectedTradeDate)||quotes?.verified!==true||quotes.date!==expectedTradeDate||!(quotes.prices instanceof Map))
  return {status:'BLOCKED_UNVERIFIED_SESSION',events:[],skipped:rules.length};
 const hm=new Map(holdings.map(h=>[h.market+':'+h.code,h]));
 if(hm.size!==holdings.length)throw Error('Duplicate holding');
 const seen=new Set(),events=[];let skipped=0;
 for(const r of rules){
  const k=r.market+':'+r.code,identity=k+':'+r.ruleKind;
  if(seen.has(identity))throw Error('Duplicate rule');seen.add(identity);
  const quote=quotes.prices.get(k);
  const p=quote?.date===expectedTradeDate&&quote?.ordinaryStockVerified===true?fixed(quote.close,4,max):null;
  if(p===null){skipped++;continue}
  const t=BigInt(r.threshold);let hit=false,observation;
  if(r.ruleKind==='above'||r.ruleKind==='below'){
   hit=r.ruleKind==='above'?p>=t:p<=t;observation=decimal(p,4)+'元';
  }else{
   const h=hm.get(k);
   if(!h||typeof h.cost!=='string'||!/^[1-9]\d{0,12}$/u.test(h.cost)||BigInt(h.cost)>max||!Number.isSafeInteger(h.shares)||h.shares<1||h.shares>9999999){skipped++;continue}
   const trip=roundTrip({buyPrice:BigInt(h.cost),sellPrice:p,shares:h.shares,product:'stock',discountBps:10000});
   const n=trip.netProfit*10000n,d=trip.buy.cash;
   hit=r.ruleKind==='profit'?n>=t*d:n<=-t*d;
   observation=decimal(n/d,2)+'%';
  }
  if(hit)events.push({eventId:hash(JSON.stringify(['close-alert-v1',scope,identity,expectedTradeDate])),market:r.market,code:r.code,kind:r.ruleKind,tradeDate:expectedTradeDate,observation});
 }
 return {status:'PREVIEW_ONLY',events,skipped};
}
export function formatAlertPreview(plan){
 if(plan.status!=='PREVIEW_ONLY')return '提醒預覽暫停：尚未核實最新已完成交易日及行情來源。';
 return ['收盤風險提醒預覽（未推播）',...plan.events.map(e=>e.tradeDate+' '+e.code+' '+label[e.kind]+'｜'+e.observation),
  '符合條件 '+plan.events.length+' 項；資料不足略過 '+plan.skipped+' 項。',
  '同一規則每日最多一個候選識別碼；不是盤中到價、成交保證或交易指令。'].join('\n');
}
