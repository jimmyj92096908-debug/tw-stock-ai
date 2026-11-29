"""Durable, fail-closed daily push. Requires separately authorized SQL migration."""
import hashlib
import re
import uuid
from datetime import date

import psycopg

if __package__:
    from .line_push_safety import check_free_quota, safe_push
else:
    from line_push_safety import check_free_quota, safe_push


def send_private_report(database_url, token, data, message):
    recipients = data["recipients"]
    if (len(recipients) != 1 or not re.fullmatch(r"U[0-9a-f]{32}", recipients[0])
            or not token or not isinstance(message, str) or not 0 < len(message) <= 4900):
        raise RuntimeError("Invalid private push contract")
    user = recipients[0]
    day = date.fromisoformat(str(data["trade_date"])).isoformat()
    event_id = "daily-report:" + day + ":" + hashlib.sha256(user.encode()).hexdigest()[:16]
    body_hash = hashlib.sha256(message.encode()).hexdigest()

    # Dedicated connection: session lock survives reservation commits, and
    # releases automatically on connection loss. Never use transaction pooling.
    with psycopg.connect(database_url, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (event_id,))
            if not cur.fetchone()[0]:
                raise RuntimeError("Private push already running")
            conn.commit()
            try:
                cur.execute("SELECT 1 FROM public.line_messages WHERE event_id=%s", (event_id,))
                if cur.fetchone():
                    return 0
                cur.execute("""INSERT INTO public.line_daily_push_outbox
                    (event_id, payload_sha256, retry_key)
                    VALUES (%s,%s,%s) ON CONFLICT (event_id) DO NOTHING""",
                    (event_id, body_hash, uuid.uuid4()))
                conn.commit()
                cur.execute("""SELECT payload_sha256,retry_key,state,attempts,
                    created_at > clock_timestamp() - interval '23 hours'
                    FROM public.line_daily_push_outbox WHERE event_id=%s""", (event_id,))
                stored_hash, retry_key, state, attempts, within_window = cur.fetchone()
                if state == "accepted":
                    return 0
                if (stored_hash != body_hash or state != "pending"
                        or not within_window or attempts >= 3):
                    raise RuntimeError("Private push requires manual reconciliation")
                # Check actual quota before each attempt; no push if unknown.
                check_free_quota(token)
                cur.execute("""UPDATE public.line_daily_push_outbox
                    SET attempts=attempts+1
                    WHERE event_id=%s AND state='pending' AND attempts<3
                      AND created_at > clock_timestamp() - interval '23 hours'""", (event_id,))
                if cur.rowcount != 1:
                    raise RuntimeError("Private push reservation rejected")
                conn.commit()  # durable before any external side effect
                response = safe_push(token, user, message, retry_key=retry_key)
                if not 200 <= response.status_code < 300:
                    cur.execute("""UPDATE public.line_daily_push_outbox
                        SET state='blocked' WHERE event_id=%s""", (event_id,))
                    conn.commit()
                    raise RuntimeError("Private push blocked: HTTP " + str(response.status_code))
                cur.execute("""INSERT INTO public.line_messages
                    (event_id,line_user_id,message_type,message_text)
                    VALUES (%s,%s,'outgoing_daily_report',%s)
                    ON CONFLICT (event_id) DO NOTHING""", (event_id,user,message))
                cur.execute("""UPDATE public.line_daily_push_outbox
                    SET state='accepted' WHERE event_id=%s""", (event_id,))
                conn.commit()
                return 1
            finally:
                conn.rollback()
                cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (event_id,))
                conn.commit()
