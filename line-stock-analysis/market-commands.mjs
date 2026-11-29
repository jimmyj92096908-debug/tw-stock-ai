// Candidate only: exact commands, bounded read-only SQL.
export const MARKET_SQL = "WITH official_receipts AS (\n SELECT observed_at,snapshot FROM public.official_issuer_weekly_snapshots\n UNION ALL\n SELECT observed_at,snapshot FROM public.official_issuer_snapshot_corrections\n), current_receipt AS (\n SELECT observed_at,snapshot FROM official_receipts\n WHERE observed_at >= CURRENT_TIMESTAMP - INTERVAL '14 days' AND observed_at <= CURRENT_TIMESTAMP\n ORDER BY observed_at DESC LIMIT 1\n), official_current_listed AS (\n SELECT DISTINCT r.market,r.stock_id FROM current_receipt c\n CROSS JOIN LATERAL jsonb_to_recordset(c.snapshot->'records') AS r(market text,stock_id text)\n WHERE r.market IN ('twse','tpex') AND r.stock_id ~ '^[1-9][0-9]{3}$'\n AND r.stock_id NOT IN ('1589','1808')\n), latest AS (\n SELECT MAX(trade_date) AS day FROM public.daily_prices\n WHERE close > 0 AND close::text NOT IN ('NaN','Infinity','-Infinity')\n AND trade_date <= (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Taipei')::date\n)\nSELECT a.market,latest.day::text AS trade_date,COUNT(*)::int AS eligible,\n COUNT(p.stock_id)::int AS priced,\n COUNT(*) FILTER (WHERE p.price_change>0 AND p.price_change::text NOT IN ('NaN','Infinity','-Infinity'))::int AS up,\n COUNT(*) FILTER (WHERE p.price_change<0 AND p.price_change::text NOT IN ('NaN','Infinity','-Infinity'))::int AS down,\n COUNT(*) FILTER (WHERE p.price_change=0)::int AS flat\n FROM official_current_listed a CROSS JOIN latest\n LEFT JOIN public.daily_prices p ON p.market=a.market AND p.stock_id=a.stock_id\n AND p.trade_date=latest.day AND p.close>0 AND p.close::text NOT IN ('NaN','Infinity','-Infinity')\n GROUP BY a.market,latest.day ORDER BY a.market";
export const STRATEGY_SQL = "WITH official_receipts AS (\n SELECT observed_at,snapshot FROM public.official_issuer_weekly_snapshots\n UNION ALL\n SELECT observed_at,snapshot FROM public.official_issuer_snapshot_corrections\n), current_receipt AS (\n SELECT observed_at,snapshot FROM official_receipts\n WHERE observed_at >= CURRENT_TIMESTAMP - INTERVAL '14 days' AND observed_at <= CURRENT_TIMESTAMP\n ORDER BY observed_at DESC LIMIT 1\n), official_current_listed AS (\n SELECT DISTINCT r.market,r.stock_id FROM current_receipt c\n CROSS JOIN LATERAL jsonb_to_recordset(c.snapshot->'records') AS r(market text,stock_id text)\n WHERE r.market IN ('twse','tpex') AND r.stock_id ~ '^[1-9][0-9]{3}$'\n AND r.stock_id NOT IN ('1589','1808')\n), latest AS (\n SELECT MAX(trade_date) AS day FROM public.daily_prices\n WHERE close > 0 AND close::text NOT IN ('NaN','Infinity','-Infinity')\n AND trade_date <= (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Taipei')::date\n),\n score_day AS (\n SELECT MAX(c.as_of_date) AS day FROM public.daily_composite_scores c CROSS JOIN latest\n WHERE c.as_of_date<=latest.day AND c.total_score BETWEEN 0 AND 100\n ), ranked AS (\n SELECT p.market,p.stock_id,sm.stock_name,c.as_of_date::text AS score_date,\n CASE $1::text WHEN 'total' THEN c.total_score WHEN 'short' THEN c.short_term_score\n WHEN 'swing' THEN c.swing_score WHEN 'long' THEN c.long_term_score END AS score\n FROM official_current_listed a JOIN public.daily_prices p USING(market,stock_id)\n JOIN public.stock_master sm USING(market,stock_id)\n JOIN public.daily_composite_scores c ON c.market=p.market AND c.stock_id=p.stock_id AND c.as_of_date=p.trade_date\n CROSS JOIN score_day WHERE p.trade_date=score_day.day AND p.close>0\n AND p.close::text NOT IN ('NaN','Infinity','-Infinity')\n )\n SELECT market,stock_id,stock_name,score_date,score FROM ranked\n WHERE score BETWEEN 0 AND 100 ORDER BY score DESC,market,stock_id LIMIT 10";
const labels=Object.freeze({total:'綜合',short:'短線',swing:'波段',long:'長線'});
const commands=new Map([['今日選股','total'],['短線','short'],['短線排行','short'],['波段','swing'],['波段排行','swing'],['長線','long'],['長線排行','long']]);
export function parseMarketCommand(text) {
 if(['市場趨勢','市場分析','市場概況'].includes(text)) return {kind:'market'};
 return commands.has(text)?{kind:'strategy',strategy:commands.get(text)}:null;
}
const note='既有歷史資料與因子評分；非即時行情、非正式 AI 預測或買賣指令。';
const dayOk=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/u.test(v);
export function formatMarket(rows) {
 if(!Array.isArray(rows)||!rows.length) return '尚無有效官方上市櫃名單或行情資料。';
 const dates=new Set(rows.map(r=>r.trade_date)),markets=new Set();
 if(dates.size!==1||!dayOk(rows[0].trade_date)) return '尚無一致的市場行情日期。';
 const lines=['上市櫃股票市場廣度（非大盤指數）','資料日：'+rows[0].trade_date];
 for(const r of rows){
  if(!['twse','tpex'].includes(r.market)||markets.has(r.market)||
   ![r.eligible,r.priced,r.up,r.down,r.flat].every(v=>Number.isInteger(v)&&v>=0)||
   r.priced>r.eligible||r.up+r.down+r.flat>r.priced) return '市場統計未通過驗證。';
  markets.add(r.market);
  lines.push((r.market==='twse'?'上市':'上櫃')+'｜行情 '+r.priced+'/'+r.eligible+'｜上漲 '+r.up+' 下跌 '+r.down+' 平盤 '+r.flat+' 漲跌不明 '+(r.priced-r.up-r.down-r.flat));
 }
 if(markets.size!==2) lines.push('部分市場未有有效名單。');
 return [...lines,note].join('\n');
}
export function formatStrategy(rows,strategy){
 if(!Object.hasOwn(labels,strategy)) throw Error('Unapproved strategy');
 if(!Array.isArray(rows)||!rows.length) return labels[strategy]+'：目前沒有符合條件的評分。';
 const date=rows[0].score_date;
 if(!dayOk(date)||rows.some(r=>r.score_date!==date||r.score==null||
 !Number.isFinite(Number(r.score))||Number(r.score)<0||Number(r.score)>100||
 !/^[1-9][0-9]{3}$/u.test(r.stock_id)||['1589','1808'].includes(r.stock_id))) return '評分資料未通過驗證。';
 return [labels[strategy]+'評分觀察清單｜資料日：'+date,
 ...rows.slice(0,10).map((r,i)=>(i+1)+'. '+r.stock_id+' '+String(r.stock_name??'').replace(/[\x00-\x1f\x7f]/gu,' ').slice(0,35)+'｜'+Number(r.score).toFixed(1)+' 分'),
 '請輸入股票代碼查詢個股；數字序號仍對應原「清單」。',note].join('\n');
}
export async function marketReply(parsed,query){
 if(parsed.kind==='market') return formatMarket((await query(MARKET_SQL,[]))?.rows);
 if(parsed.kind==='strategy'&&Object.hasOwn(labels,parsed.strategy)) return formatStrategy((await query(STRATEGY_SQL,[parsed.strategy]))?.rows,parsed.strategy);
 throw Error('Unapproved market command');
}
