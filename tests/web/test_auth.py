import hmac
import json
from hashlib import sha256
from urllib.parse import urlencode

import pytest

from pendler.web.auth import AuthError, validate_init_data

TOKEN = "123:ABC"
NOW = 1_800_000_000
U42 = json.dumps({"id": 42, "first_name": "N"})
U7 = json.dumps({"id": 7})


def sign(fields: dict, token: str = TOKEN) -> str:
    fields = {k: str(v) for k, v in fields.items()}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), sha256).digest()
    return urlencode({**fields, "hash": hmac.new(secret, check.encode(), sha256).hexdigest()})


def test_valid():
    assert validate_init_data(sign({"user": U42, "auth_date": NOW}), TOKEN, 42, now=NOW) == 42


def test_wrong_user():
    with pytest.raises(AuthError):
        validate_init_data(sign({"user": U7, "auth_date": NOW}), TOKEN, 42, now=NOW)


def test_expired():
    with pytest.raises(AuthError):
        validate_init_data(sign({"user": U42, "auth_date": NOW - 90000}), TOKEN, 42, now=NOW)


def test_tampered():
    with pytest.raises(AuthError):
        validate_init_data(sign({"user": U42, "auth_date": NOW}) + "x", TOKEN, 42, now=NOW)


def test_wrong_token():
    with pytest.raises(AuthError):
        validate_init_data(sign({"user": U42, "auth_date": NOW}, "999:XYZ"), TOKEN, 42, now=NOW)


def test_missing_hash():
    with pytest.raises(AuthError):
        validate_init_data("user=%7B%7D", TOKEN, 42, now=NOW)
