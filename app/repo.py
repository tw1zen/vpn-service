# -*- coding: utf-8 -*-
"""Репозитории: доступ к данным. Мост между БД и сервисами."""
import time
from typing import Optional

from . import db
from .crypto_lib import hash_password, verify_password
from .db import execute, query, query_one, row_to_dict
from . import wg


# ---------- Пользователи ----------

def find_user_by_email(email: str) -> Optional[dict]:
    row = query_one("SELECT * FROM users WHERE email=?", (email,))
    return row_to_dict(row) if row else None


def find_user_by_id(user_id: int) -> Optional[dict]:
    row = query_one("SELECT * FROM users WHERE id=?", (user_id,))
    return row_to_dict(row) if row else None


def find_user_by_telegram(telegram_id: int) -> Optional[dict]:
    row = query_one("SELECT * FROM users WHERE telegram_id=?", (telegram_id,))
    return row_to_dict(row) if row else None


def create_user(email: str, password: str, role: str = "user",
                telegram_id: Optional[int] = None) -> dict:
    now = time.time()
    cur = execute(
        """INSERT INTO users(email, password_hash, role, telegram_id, is_active,
                             created_at, updated_at)
           VALUES (?,?,?,?,1,?,?)""",
        (email, hash_password(password), role, telegram_id, now, now),
    )
    return find_user_by_id(cur.lastrowid)


def verify_user_credentials(email: str, password: str) -> Optional[dict]:
    user = find_user_by_email(email)
    if not user or not user["is_active"]:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return user


def link_telegram(user_id: int, telegram_id: int) -> None:
    execute("UPDATE users SET telegram_id=?, updated_at=? WHERE id=?",
            (telegram_id, time.time(), user_id))


def list_users() -> list[dict]:
    return [row_to_dict(r) for r in query("SELECT * FROM users ORDER BY id")]


def set_user_active(user_id: int, active: bool) -> None:
    execute("UPDATE users SET is_active=?, updated_at=? WHERE id=?",
            (1 if active else 0, time.time(), user_id))


# ---------- Пиры ----------

def list_peers_for_user(user_id: int) -> list[dict]:
    return [row_to_dict(r) for r in query(
        "SELECT * FROM peers WHERE user_id=? ORDER BY id", (user_id,))]


def find_peer(peer_id: int) -> Optional[dict]:
    row = query_one("SELECT * FROM peers WHERE id=?", (peer_id,))
    return row_to_dict(row) if row else None


def create_peer_for_user(user_id: int, name: str) -> dict:
    return wg.create_peer(user_id, name)


def delete_peer(peer_id: int) -> bool:
    peer = find_peer(peer_id)
    if not peer:
        return False
    wg.remove_peer_from_server(peer)
    execute("DELETE FROM peers WHERE id=?", (peer_id,))
    return True


def toggle_peer(peer_id: int, enabled: bool) -> Optional[dict]:
    execute("UPDATE peers SET enabled=?, updated_at=? WHERE id=?",
            (1 if enabled else 0, time.time(), peer_id))
    return find_peer(peer_id)


# ---------- Сессии ----------

def create_session(user_id: int, token: str, ttl_seconds: int) -> None:
    now = time.time()
    execute("INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (token, user_id, now, now + ttl_seconds))


def find_session(token: str) -> Optional[dict]:
    row = query_one("SELECT * FROM sessions WHERE token=?", (token,))
    if not row:
        return None
    s = row_to_dict(row)
    if s["expires_at"] < time.time():
        execute("DELETE FROM sessions WHERE token=?", (token,))
        return None
    return s


def delete_session(token: str) -> None:
    execute("DELETE FROM sessions WHERE token=?", (token,))


# ---------- Аудит ----------

def audit(user_id: Optional[int], action: str, detail: str = "", ip: str = "") -> None:
    execute("INSERT INTO audit_log(user_id, action, detail, ip, created_at) VALUES (?,?,?,?,?)",
            (user_id, action, detail, ip, time.time()))


def list_audit(limit: int = 100) -> list[dict]:
    rows = query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
    return [row_to_dict(r) for r in rows]


# ---------- Bootstrap ----------

def bootstrap_admin(email: str, password: str) -> None:
    """Создаёт админа при первом запуске, если его нет."""
    from .config import settings
    existing = find_user_by_email(email)
    if existing:
        return
    create_user(email, password, role="admin")
    audit(None, "bootstrap_admin", f"email={email}")


def ensure_schema() -> None:
    from .db import init_db
    init_db()
