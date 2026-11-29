// Dedicated transaction connection required; never pass production owner credentials.
import {createHash} from 'node:crypto';
import {validRule} from './private-alerts.mjs';
const hash=s=>createHash('sha256').update(s).digest('hex');
function scopeOk(s){if(!/^[a-f0-9]{64}$/u.test(s||''))throw Error('Invalid scope')}
export function createPortfolioStore(connect){
 async function tx(scope,fn){
  scopeOk(scope);const db=await connect();
  try{
   await db.query('BEGIN');
   const r=await fn(db);
   await db.query('COMMIT');return r;
  }catch(e){try{await db.query('ROLLBACK')}catch{}throw e}
  finally{db.release()}
 }
 return {
  async read(scope){
   return tx(scope,async db=>{
    await db.query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY');
    const a=await db.query('SELECT cash_scaled::text AS cash FROM public.line_private_portfolio_account WHERE owner_scope=$1',[scope]);
    const h=await db.query('SELECT market,stock_id AS code,shares,cost_scaled::text AS cost FROM public.line_private_portfolio_holding WHERE owner_scope=$1 ORDER BY market,stock_id',[scope]);
    return {cash:a.rows[0]?.cash??null,holdings:h.rows};
   });
  },
  async readAlerts(scope){
   return tx(scope,async db=>{
    await db.query('SET TRANSACTION READ ONLY');
    const r=await db.query('SELECT market,stock_id AS code,rule_kind AS "ruleKind",threshold_scaled::text AS threshold FROM public.line_private_alert_rule WHERE owner_scope=$1 ORDER BY market,stock_id,rule_kind',[scope]);
    return r.rows;
   });
  },
  async apply(scope,event,cmd){
   if(typeof event!=='string'||!event||event.length>256||!['set','delete','cash','alert_set','alert_delete'].includes(cmd?.kind))throw Error('Invalid mutation');
   return tx(scope,async db=>{
    await db.query('INSERT INTO public.line_private_portfolio_account(owner_scope) VALUES($1) ON CONFLICT DO NOTHING',[scope]);
    await db.query('SELECT owner_scope FROM public.line_private_portfolio_account WHERE owner_scope=$1 FOR UPDATE',[scope]);
    const eh=hash(event),ch=hash(JSON.stringify(cmd));
    const old=await db.query('SELECT command_hash FROM public.line_private_portfolio_event WHERE owner_scope=$1 AND event_hash=$2',[scope,eh]);
    if(old.rows.length){
     if(old.rows[0].command_hash!==ch)throw Error('Event payload mismatch');
     return 'duplicate';
    }
    if(cmd.kind==='alert_set'){
     if(!validRule(cmd))throw Error('Invalid rule');
     const n=await db.query('SELECT COUNT(*)::int AS n,COUNT(*) FILTER(WHERE market=$2 AND stock_id=$3 AND rule_kind=$4)::int AS existing FROM public.line_private_alert_rule WHERE owner_scope=$1',[scope,cmd.market,cmd.code,cmd.ruleKind]);
     if(n.rows[0].n>=100&&!n.rows[0].existing)throw Error('Alert limit reached');
     await db.query('INSERT INTO public.line_private_alert_rule(owner_scope,market,stock_id,rule_kind,threshold_scaled) VALUES($1,$2,$3,$4,$5) ON CONFLICT(owner_scope,market,stock_id,rule_kind) DO UPDATE SET threshold_scaled=EXCLUDED.threshold_scaled',[scope,cmd.market,cmd.code,cmd.ruleKind,cmd.threshold]);
    }else if(cmd.kind==='alert_delete'){
     await db.query('DELETE FROM public.line_private_alert_rule WHERE owner_scope=$1 AND market=$2 AND stock_id=$3 AND rule_kind=$4',[scope,cmd.market,cmd.code,cmd.ruleKind]);
    }else if(cmd.kind==='cash'){
     await db.query('UPDATE public.line_private_portfolio_account SET cash_scaled=$2 WHERE owner_scope=$1',[scope,cmd.cash]);
    }else if(cmd.kind==='delete'){
     await db.query('DELETE FROM public.line_private_portfolio_holding WHERE owner_scope=$1 AND market=$2 AND stock_id=$3',[scope,cmd.market,cmd.code]);
    }else{
     const count=await db.query('SELECT COUNT(*)::int AS n,COUNT(*) FILTER(WHERE market=$2 AND stock_id=$3)::int AS existing FROM public.line_private_portfolio_holding WHERE owner_scope=$1',[scope,cmd.market,cmd.code]);
     if(count.rows[0].n>=50&&!count.rows[0].existing)throw Error('Portfolio limit reached');
     await db.query('INSERT INTO public.line_private_portfolio_holding(owner_scope,market,stock_id,shares,cost_scaled) VALUES($1,$2,$3,$4,$5) ON CONFLICT(owner_scope,market,stock_id) DO UPDATE SET shares=EXCLUDED.shares,cost_scaled=EXCLUDED.cost_scaled',[scope,cmd.market,cmd.code,cmd.shares,cmd.cost]);
    }
    await db.query('INSERT INTO public.line_private_portfolio_event(owner_scope,event_hash,command_hash) VALUES($1,$2,$3)',[scope,eh,ch]);
    return 'applied';
   });
  }
 };
}
