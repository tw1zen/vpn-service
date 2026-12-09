# -*- coding: utf-8 -*-
"""Общие фикстуры: поднимаем изолированный сервер с временной БД."""
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import urllib.error
import json

os.environ.setdefault("VPN_DB_PATH", tempfile.mktemp(suffix=".db"))
os.environ.setdefault("VPN_WG_SIMULATE", "1")
os.environ.setdefault("VPN_SECRET_KEY", "test-secret-key")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, server, repo  # noqa: E402
from app.config import settings  # noqa: E402


class ServerFixture:
    """Запускает HTTP-сервер в фоновом потоке на свободном порту."""
    _started = False
    port = None

    @classmethod
    def start(cls):
        if cls._started:
            return
        repo.ensure_schema()
        repo.bootstrap_admin(settings.admin_email, settings.admin_password)
        httpd = server.start_server(host="127.0.0.1", port=0)
        cls.port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        cls._started = True
        # ждём готовности
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/health", timeout=1) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("server did not start")


class ApiClient:
    def __init__(self, base: str | None = None):
        ServerFixture.start()
        self.base = base or f"http://127.0.0.1:{ServerFixture.port}"

    def request(self, method: str, path: str, body: dict | None = None,
                token: str | None = None) -> tuple[int, dict]:
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        def _parse(raw):
            if not raw:
                return {}
            try:
                return json.loads(raw)
            except Exception:
                return {"raw": raw.decode(errors="replace")}

        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, _parse(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _parse(e.read())

    def get(self, path, token=None):
        return self.request("GET", path, None, token)

    def post(self, path, body=None, token=None):
        return self.request("POST", path, body, token)

    def patch(self, path, body=None, token=None):
        return self.request("PATCH", path, body, token)

    def delete(self, path, token=None):
        return self.request("DELETE", path, None, token)
