from typing import Optional
# -*- coding: utf-8 -*-
"""Telegram-бот VPN-сервиса. Работает через длинный polling или webhook.

Команды:
/start      — приветствие + регистрация по email
/link       — привязать Telegram к аккаунту
/peers      — мои VPN-конфиги
/new <name> — создать конфиг
/help       — помощь
"""
import asyncio
import json
import os
import re
import sys
import urllib.parse
import urllib.request

from ..config import settings
from ..repo import (
    find_user_by_telegram, find_user_by_email, create_user,
    create_peer_for_user, list_peers_for_user, find_peer, audit,
    link_telegram, delete_peer, verify_user_credentials,
)
from ..crypto_lib import create_access_token
from .. import wg


API = "https://api.telegram.org/bot{token}/{method}"


def tg_call(method: str, data: dict) -> dict:
    url = API.format(token=settings.telegram_token, method=method)
    payload = json.dumps(data).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=35) as resp:
        return json.loads(resp.read())




def send_document(chat_id: int, filename: str, content: str) -> None:
    """Отправляет .conf файл как документ в Telegram."""
    import urllib.request
    boundary = "----VPNBOUNDARY"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="chat_id"\r\n\r\n'
        f"{chat_id}\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="caption"\r\n\r\n'
        f"{filename}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document"; filename="{filename}"\r\n'
        'Content-Type: text/plain\r\n\r\n'
    ).encode() + content.encode() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{settings.telegram_token}/sendDocument",
        data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


async def poll_updates(token: str) -> None:
    offset = 0
    while True:
        try:
            r = tg_call("getUpdates", {"offset": offset, "timeout": 25})
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message")
                if not msg or "text" not in msg:
                    continue
                chat_id = msg["chat"]["id"]
                text = msg["text"].strip()
                from_id = msg["from"]["id"]
                try:
                    reply = await handle_command(from_id, text)
                except Exception as e:
                    reply = f"Ошибка: {e}"
                if reply:
                    tg_call("sendMessage", {"chat_id": chat_id, "text": reply,
                                            "parse_mode": "HTML"})
        except Exception as e:
            print("telegram poll error:", e, file=sys.stderr)
            await asyncio.sleep(3)


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def handle_command(from_id: int, text: str) -> Optional[str]:
    if text.startswith("/start"):
        user = find_user_by_telegram(from_id)
        if user:
            return ("Привет! Твой Telegram уже привязан к аккаунту "
                    f"<b>{user['email']}</b>.\n"
                    "Команды: /peers — конфиги, /new имя — новый конфиг")
        return (
            "👋 Привет! Это бот VPN-сервиса.\n\n"
            "Если у тебя уже есть аккаунт — отправь: /link email password\n"
            "Если нет — зарегистрируйся: /reg email password\n"
            "После этого /peers — посмотреть конфиги, /new имя — создать новый."
        )

    if text.startswith("/reg ") or text.startswith("/register "):
        parts = text.split()
        if len(parts) != 3 or not EMAIL_RE.match(parts[1]):
            return "Формат: /reg email password"
        email, password = parts[1].lower(), parts[2]
        if find_user_by_email(email):
            return "Пользователь с таким email уже есть. Используй /link email password"
        user = create_user(email, password)
        link_telegram(user["id"], from_id)
        audit(user["id"], "tg_register", email)
        return f"✅ Аккаунт создан и привязан: <b>{email}</b>"

    if text.startswith("/link "):
        parts = text.split()
        if len(parts) != 3:
            return "Формат: /link email password"
        email, password = parts[1].lower(), parts[2]
        user = verify_user_credentials(email, password)
        if not user:
            return "❌ Неверный email или пароль"
        link_telegram(user["id"], from_id)
        audit(user["id"], "tg_link", email)
        return f"✅ Telegram привязан к <b>{email}</b>"

    if text.startswith("/peers"):
        user = find_user_by_telegram(from_id)
        if not user:
            return "Сначала /link email password"
        peers = list_peers_for_user(user["id"])
        if not peers:
            return "Пиров нет. Создай: /new имя"
        lines = [f"• <b>{p['name']}</b> — {p['allowed_ips']} ({'вкл' if p['enabled'] else 'выкл'})"
                 for p in peers]
        return "Твои конфиги:\n" + "\n".join(lines)

    if text.startswith("/new "):
        user = find_user_by_telegram(from_id)
        if not user:
            return "Сначала /link email password"
        name = text.split()[1][:32]
        peer = create_peer_for_user(user["id"], name)
        cfg = wg.render_client_config(peer)
        fname = f"peer-{peer['id']}.conf"
        try:
            send_document(from_id, fname, cfg)
        except Exception as e:
            audit(user["id"], "tg_peer_create_failed", str(e))
            return f"Конфиг создан, но не отправлен: {e}"
        audit(user["id"], "tg_peer_create", peer["public_key"])
        return None

    if text.startswith("/del "):
        user = find_user_by_telegram(from_id)
        if not user:
            return "Сначала /link email password"
        try:
            pid = int(text.split()[1])
        except ValueError:
            return "Формат: /del peer_id"
        peer = find_peer(pid)
        if not peer or peer["user_id"] != user["id"]:
            return "Пир не найден"
        delete_peer(pid)
        return f"✅ Пир {pid} удалён"

    if text.startswith("/help"):
        return (
            "<b>Команды</b>\n"
            "/start — приветствие\n"
            "/reg email password — регистрация\n"
            "/link email password — привязка аккаунта\n"
            "/peers — список конфигов\n"
            "/new имя — создать конфиг\n"
            "/del peer_id — удалить конфиг"
        )

    return None


def main() -> None:
    if not settings.telegram_token:
        print("Не задан VPN_TELEGRAM_TOKEN", file=sys.stderr)
        sys.exit(1)
    print("Telegram bot запущен")
    asyncio.run(poll_updates(settings.telegram_token))


if __name__ == "__main__":
    main()
