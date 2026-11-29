"""Private LINE push safety. No API calls at import time."""
import re
import time
import uuid
from dataclasses import dataclass

import requests

BASE = "https://api.line.me/v2/bot/message"
FREE_LIMIT = 200
RESERVE = 20


def private_recipients(recipients, owner):
    """Fail closed: only one explicitly configured, already known private user."""
    if not isinstance(owner, str) or not re.fullmatch(r"U[0-9a-f]{32}", owner):
        raise RuntimeError("LINE owner is not configured")
    if owner not in recipients:
        raise RuntimeError("LINE owner has no existing private recipient record")
    return [owner]


def _quota_json(token, endpoint):
    try:
        r = requests.get(
            BASE + endpoint,
            headers={"Authorization": "Bearer " + token},
            timeout=15, allow_redirects=False,
        )
        if r.status_code != 200:
            raise RuntimeError("LINE quota API failed: HTTP " + str(r.status_code))
        data = r.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError("LINE quota API unavailable") from None
    if not isinstance(data, dict):
        raise RuntimeError("LINE quota response invalid")
    return data


def check_free_quota(token):
    if not token:
        raise RuntimeError("LINE token missing")
    quota = _quota_json(token, "/quota")
    limit = quota.get("value")
    if quota.get("type") != "limited" or type(limit) is not int or not 0 <= limit <= FREE_LIMIT:
        raise RuntimeError("LINE free quota cannot be confirmed")
    used = _quota_json(token, "/quota/consumption").get("totalUsage")
    if type(used) is not int or used < 0:
        raise RuntimeError("LINE quota usage invalid")
    if used + 1 > limit - RESERVE:
        raise RuntimeError("LINE quota safety reserve reached")
    return limit - used


@dataclass(frozen=True)
class Accepted:
    status_code: int = 200


def safe_push(token, user, message, *, retry_key=None):
    """One bounded retry, same UUID and exact payload; never follow redirects.

    A 409 with an accepted request ID is API acceptance, not proof of delivery.
    The caller must persist retry_key before transmission for restart safety.
    """
    key = str(uuid.UUID(str(retry_key))) if retry_key is not None else str(uuid.uuid4())
    headers = {"Authorization": "Bearer " + token,
               "Content-Type": "application/json", "X-Line-Retry-Key": key}
    payload = {"to": user, "messages": [{"type": "text", "text": message}]}
    for attempt in range(2):
        try:
            r = requests.post(BASE + "/push", headers=headers, json=payload,
                              timeout=30, allow_redirects=False)
        except requests.RequestException:
            if attempt == 0:
                time.sleep(2)
                continue
            raise RuntimeError("LINE push result uncertain; manual reconciliation required") from None
        if 200 <= r.status_code < 300:
            return Accepted()
        if r.status_code == 409 and r.headers.get("x-line-accepted-request-id"):
            return Accepted()
        if 500 <= r.status_code < 600:
            if attempt == 0:
                time.sleep(2)
                continue
            raise RuntimeError("LINE push result uncertain; manual reconciliation required")
        return r
    raise RuntimeError("LINE push result uncertain")
