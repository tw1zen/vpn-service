# -*- coding: utf-8 -*-
"""API: авторизация, пользователи, пиры, статистика."""
import time

from .config import settings
from .crypto_lib import (
    create_access_token, create_refresh_token, decode_token,
    generate_session_token, hash_password, verify_password,
)
from .repo import (
    audit, create_peer_for_user, create_session, create_user, delete_peer,
    delete_session, find_peer, find_session, find_user_by_email,
    find_user_by_id, find_user_by_telegram, link_telegram, list_audit,
    list_peers_for_user, list_users, set_user_active, toggle_peer,
    verify_user_credentials,
)
from .server import HttpError, Response, route
from . import wg
from .db import query, query_one, row_to_dict


def _auth(req):
    """Достаёт пользователя из Bearer-токена или session cookie."""
    auth = req.headers.get("authorization", "")
    token = None
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
    else:
        cookies = req.headers.get("cookie", "")
        for part in cookies.split(";"):
            if part.strip().startswith("session="):
                token = part.split("=", 1)[1].strip()
                break

    if not token:
        raise HttpError(401, "unauthorized", "Требуется авторизация")

    # JWT
    try:
        claims = decode_token(token)
        uid = int(claims["sub"])
        user = find_user_by_id(uid)
        if user and user["is_active"]:
            req.user = user
            return user
    except Exception:
        pass

    # Session-токен из БД
    s = find_session(token)
    if s:
        user = find_user_by_id(s["user_id"])
        if user and user["is_active"]:
            req.user = user
            return user

    raise HttpError(401, "unauthorized", "Неверный или истёкший токен")


def _admin(req):
    user = _auth(req)
    if user["role"] != "admin":
        raise HttpError(403, "forbidden", "Нужны права администратора")
    return user


# =====  Системные  =====

@route("GET", "/api/health")
def health(req):
    return {"status": "ok", "time": time.time(), "version": "1.0"}


@route("GET", "/api/me")
def me(req):
    user = _auth(req)
    peers = list_peers_for_user(user["id"])
    return {
        "id": user["id"], "email": user["email"], "role": user["role"],
        "telegram_id": user["telegram_id"], "is_active": bool(user["is_active"]),
        "peers_count": len(peers),
    }


# =====  Авторизация  =====

@route("POST", "/api/auth/register")
def register(req):
    email = (req.json.get("email") or "").strip().lower()
    password = req.json.get("password") or ""
    if not email or "@" not in email:
        raise HttpError(400, "bad_request", "Некорректный email")
    if len(password) < 6:
        raise HttpError(400, "bad_request", "Пароль минимум 6 символов")
    if find_user_by_email(email):
        raise HttpError(409, "conflict", "Пользователь с таким email уже существует")

    user = create_user(email, password)
    audit(user["id"], "register", email, req.handler.client_address[0])
    token = create_access_token(user["id"], user["role"])
    refresh = create_refresh_token(user["id"])
    return Response.json({
        "access_token": token, "refresh_token": refresh,
        "user": {"id": user["id"], "email": user["email"], "role": user["role"]},
    }, 201)


@route("POST", "/api/auth/login")
def login(req):
    email = (req.json.get("email") or "").strip().lower()
    password = req.json.get("password") or ""
    user = verify_user_credentials(email, password)
    if not user:
        audit(None, "login_failed", email, req.handler.client_address[0])
        raise HttpError(401, "unauthorized", "Неверный email или пароль")

    token = create_access_token(user["id"], user["role"])
    refresh = create_refresh_token(user["id"])
    session_token = generate_session_token()
    create_session(user["id"], session_token, settings.refresh_token_expire_days * 86400)
    audit(user["id"], "login", email, req.handler.client_address[0])
    return {
        "access_token": token, "refresh_token": refresh,
        "session_token": session_token,
        "user": {"id": user["id"], "email": user["email"], "role": user["role"]},
    }


@route("POST", "/api/auth/refresh")
def refresh(req):
    auth = req.headers.get("authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else ""
    if not token:
        raise HttpError(401, "unauthorized", "Нужен refresh-токен")
    try:
        claims = decode_token(token)
        if claims.get("type") != "refresh":
            raise ValueError()
    except Exception:
        raise HttpError(401, "unauthorized", "Неверный refresh-токен")
    user = find_user_by_id(int(claims["sub"]))
    if not user or not user["is_active"]:
        raise HttpError(401, "unauthorized", "Пользователь не найден")
    return {
        "access_token": create_access_token(user["id"], user["role"]),
        "user": {"id": user["id"], "email": user["email"], "role": user["role"]},
    }


@route("POST", "/api/auth/logout")
def logout(req):
    auth = req.headers.get("authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else ""
    if token:
        delete_session(token)
    return {"ok": True}


# =====  Пиры  =====

@route("GET", "/api/peers")
def list_my_peers(req):
    user = _auth(req)
    peers = list_peers_for_user(user["id"])
    # Скрыть приватные ключи от обычного юзера
    safe = []
    for p in peers:
        q = dict(p)
        q.pop("private_key", None)
        safe.append(q)
    return {"peers": safe}


@route("POST", "/api/peers")
def create_my_peer(req):
    user = _auth(req)
    name = (req.json.get("name") or "").strip() or f"peer-{user['id']}"
    peer = create_peer_for_user(user["id"], name)
    audit(user["id"], "peer_create", peer["public_key"])
    cfg = wg.render_client_config(peer)
    safe = {k: v for k, v in peer.items() if k not in ("private_key", "preshared_key")}
    return Response.json({"peer": safe, "config": cfg}, 201)


@route("GET", "/api/peers/{peer_id}")
def get_my_peer(req, peer_id: str):
    user = _auth(req)
    peer = find_peer(int(peer_id))
    if not peer or (peer["user_id"] != user["id"] and user["role"] != "admin"):
        raise HttpError(404, "not_found", "Пир не найден")
    q = dict(peer)
    q.pop("private_key", None)
    cfg = wg.render_client_config(peer)
    return {"peer": q, "config": cfg}


@route("DELETE", "/api/peers/{peer_id}")
def delete_my_peer(req, peer_id: str):
    user = _auth(req)
    peer = find_peer(int(peer_id))
    if not peer or (peer["user_id"] != user["id"] and user["role"] != "admin"):
        raise HttpError(404, "not_found", "Пир не найден")
    ok = delete_peer(peer["id"])
    audit(user["id"], "peer_delete", peer["public_key"])
    return {"ok": ok}


@route("PATCH", "/api/peers/{peer_id}")
def patch_my_peer(req, peer_id: str):
    user = _auth(req)
    peer = find_peer(int(peer_id))
    if not peer or (peer["user_id"] != user["id"] and user["role"] != "admin"):
        raise HttpError(404, "not_found", "Пир не найден")
    if "enabled" in req.json:
        peer = toggle_peer(peer["id"], bool(req.json["enabled"]))
    return {"peer": {k: v for k, v in peer.items() if k != "private_key"}}


# =====  Админ  =====

@route("GET", "/api/admin/users")
def admin_users(req):
    _admin(req)
    return {"users": list_users()}


@route("GET", "/api/admin/peers")
def admin_peers(req):
    _admin(req)
    rows = query("SELECT * FROM peers ORDER BY id")
    return {"peers": [row_to_dict(r) for r in rows]}


@route("PATCH", "/api/admin/users/{user_id}")
def admin_patch_user(req, user_id: str):
    admin = _admin(req)
    target = find_user_by_id(int(user_id))
    if not target:
        raise HttpError(404, "not_found", "Пользователь не найден")
    if "is_active" in req.json:
        set_user_active(target["id"], bool(req.json["is_active"]))
        audit(admin["id"], "admin_user_toggle",
              f"uid={target['id']} active={req.json['is_active']}")
    if "role" in req.json and req.json["role"] in ("user", "admin"):
        from .db import execute
        execute("UPDATE users SET role=?, updated_at=? WHERE id=?",
                (req.json["role"], time.time(), target["id"]))
        audit(admin["id"], "admin_user_role", f"uid={target['id']} role={req.json['role']}")
    return {"user": find_user_by_id(target["id"])}


@route("GET", "/api/admin/stats")
def admin_stats(req):
    _admin(req)
    total_users = query_one("SELECT COUNT(*) c FROM users")["c"]
    total_peers = query_one("SELECT COUNT(*) c FROM peers")["c"]
    enabled = query_one("SELECT COUNT(*) c FROM peers WHERE enabled=1")["c"]
    sessions = query_one("SELECT COUNT(*) c FROM sessions WHERE expires_at > ?",
                         (time.time(),))["c"]
    return {
        "users": total_users, "peers": total_peers,
        "peers_enabled": enabled, "sessions": sessions,
        "mode": "production" if not wg.SIMULATE else "simulate",
    }


@route("GET", "/api/admin/audit")
def admin_audit(req):
    _admin(req)
    return {"audit": list_audit(200)}


@route("GET", "/api/admin/config")
def admin_config(req):
    _admin(req)
    priv, pub = wg.ensure_server_keys()
    subnet = __import__("ipaddress").ip_network(settings.wg_subnet)
    server_ip = str(next(subnet.hosts()))
    conf = wg._server_keys_path().read_text(encoding="utf-8") if wg._server_keys_path().exists() else ""
    return {
        "wg_interface": settings.wg_interface, "listen_port": settings.wg_port,
        "subnet": settings.wg_subnet, "server_ip": server_ip,
        "public_key": pub, "simulate": wg.SIMULATE, "conf": conf,
    }
