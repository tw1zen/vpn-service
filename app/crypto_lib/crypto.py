from typing import Optional
# -*- coding: utf-8 -*-
"""Криптография: JWT (HS256) и хэширование паролей — без внешних зависимостей."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from ..config import settings


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _hmac_sha256(key: bytes, message: bytes) -> bytes:
    return hmac.new(key, message, hashlib.sha256).digest()


# ----------  Пароли  ----------

_ITERATIONS = 200_000


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """PBKDF2-HMAC-SHA256. Формат: pbkdf2$iterations$salt_b64$hash_b64"""
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return "pbkdf2${}${}${}".format(
        _ITERATIONS,
        _b64url_encode(salt),
        _b64url_encode(digest),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), _b64url_decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(digest, _b64url_decode(hash_b64))
    except Exception:
        return False


# ----------  JWT  ----------

def _encode(payload: dict) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    head_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode())
    pay_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{head_b64}.{pay_b64}".encode()
    sig = _hmac_sha256(settings.secret_key.encode(), signing_input)
    return f"{head_b64}.{pay_b64}.{_b64url_encode(sig)}"


def _decode(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Неверный токен")
    head_b64, pay_b64, sig_b64 = parts
    signing_input = f"{head_b64}.{pay_b64}".encode()
    expected = _hmac_sha256(settings.secret_key.encode(), signing_input)
    if not hmac.compare_digest(sig_b64, _b64url_encode(expected)):
        raise ValueError("Неверная подпись")
    claims = json.loads(_b64url_decode(pay_b64))
    if claims.get("exp", 0) < time.time():
        raise ValueError("Токен истёк")
    return claims


def create_access_token(user_id: int, role: str = "user") -> str:
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + settings.access_token_expire_minutes * 60,
    }
    return _encode(payload)


def create_refresh_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "iat": int(time.time()),
        "exp": int(time.time()) + settings.refresh_token_expire_days * 86400,
    }
    return _encode(payload)


decode_token = _decode


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)
