-- Proposed only. Apply after portfolio schema in disposable CI.
CREATE TABLE IF NOT EXISTS public.line_private_alert_rule (
 owner_scope text NOT NULL REFERENCES public.line_private_portfolio_account(owner_scope),
 market text NOT NULL CHECK(market IN ('twse','tpex')),
 stock_id text NOT NULL CHECK(stock_id ~ '^[1-9][0-9]{3}$' AND stock_id NOT IN ('1589','1808')),
 rule_kind text NOT NULL CHECK(rule_kind IN ('above','below','profit','loss')),
 threshold_scaled bigint NOT NULL CHECK(threshold_scaled>0 AND
  ((rule_kind IN ('above','below') AND threshold_scaled<=1000000000000) OR
   (rule_kind IN ('profit','loss') AND threshold_scaled<=10000))),
 PRIMARY KEY(owner_scope,market,stock_id,rule_kind)
);
