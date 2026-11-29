-- PROPOSED ONLY. Never apply to production before explicit approval.
-- No recipient ID or message body in this outbox; hash locks exact payload.
CREATE TABLE IF NOT EXISTS public.line_daily_push_outbox (
    event_id text PRIMARY KEY,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    retry_key uuid NOT NULL UNIQUE,
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','accepted','blocked')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
