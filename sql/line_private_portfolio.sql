-- PROPOSED ONLY. No production migration or grants authorized.
CREATE TABLE IF NOT EXISTS public.line_private_portfolio_account (
 owner_scope text PRIMARY KEY CHECK(owner_scope ~ '^[a-f0-9]{64}$'),
 cash_scaled bigint CHECK(cash_scaled BETWEEN 0 AND 1000000000000)
);
CREATE TABLE IF NOT EXISTS public.line_private_portfolio_holding (
 owner_scope text NOT NULL REFERENCES public.line_private_portfolio_account(owner_scope),
 market text NOT NULL CHECK(market IN ('twse','tpex')),
 stock_id text NOT NULL CHECK(stock_id ~ '^[1-9][0-9]{3}$'),
 shares integer NOT NULL CHECK(shares BETWEEN 1 AND 9999999),
 cost_scaled bigint NOT NULL CHECK(cost_scaled BETWEEN 1 AND 1000000000000),
 PRIMARY KEY(owner_scope,market,stock_id)
);
CREATE TABLE IF NOT EXISTS public.line_private_portfolio_event (
 owner_scope text NOT NULL REFERENCES public.line_private_portfolio_account(owner_scope),
 event_hash text NOT NULL CHECK(event_hash ~ '^[a-f0-9]{64}$'),
 command_hash text NOT NULL CHECK(command_hash ~ '^[a-f0-9]{64}$'),
 PRIMARY KEY(owner_scope,event_hash)
);
