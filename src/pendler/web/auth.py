"""Проверка Telegram WebApp initData (HMAC-SHA256, стандарт Telegram)."""

from __future__ import annotations

import hmac
import json
import time
from hashlib import sha256
from urllib.parse import parse_qsl


class AuthError(Exception):
    pass


def validate_init_data(init_data: str, bot_token: str, allowed_user_id: int, max_age_s: int = 86400,
                       now: float | None = None) -> int:
    """Возвращает id пользователя или бросает AuthError."""
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", None)
    if not received:
        raise AuthError("no hash")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, check.encode(), sha256).hexdigest(), received):
        raise AuthError("bad hash")
    try:
        auth_date = int(pairs["auth_date"])
        user_id = int(json.loads(pairs["user"])["id"])
    except (KeyError, ValueError, TypeError):
        raise AuthError("bad payload") from None
    if (now if now is not None else time.time()) - auth_date > max_age_s:
        raise AuthError("expired")
    if user_id != allowed_user_id:
        raise AuthError("foreign user")
    return user_id
