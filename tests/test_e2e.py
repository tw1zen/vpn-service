# -*- coding: utf-8 -*-
"""Настоящий E2E: запускаем сервер отдельным процессом и проходим полный сценарий пользователя."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import unittest
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method, url, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        def parse(raw):
            if not raw:
                return {}
            try:
                return json.loads(raw)
            except Exception:
                return raw.decode(errors="replace")

        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, parse(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else {}
        except Exception:
            return e.code, {}


class FullE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        import tempfile
        cls.db_path = tempfile.mktemp(suffix=".db")
        env = dict(os.environ)
        env["VPN_DB_PATH"] = cls.db_path
        env["VPN_WG_SIMULATE"] = "1"
        env["VPN_HOST"] = "127.0.0.1"
        env["VPN_PORT"] = str(cls.port)
        env["VPN_SECRET_KEY"] = "e2e-secret"
        env["VPN_ADMIN_EMAIL"] = "e2e_admin@vpn.local"
        env["VPN_ADMIN_PASSWORD"] = "e2e-admin-pass"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "app.main"],
            cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(100):
            try:
                s, _b = http("GET", cls.base + "/api/health")
                if s == 200:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        out = cls.proc.stdout.read(4000).decode(errors="replace") if cls.proc.stdout else ""
        cls.proc.kill()
        raise RuntimeError("server did not start:\n" + out)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def test_full_user_journey(self):
        email = f"journey_{uuid.uuid4().hex[:8]}@example.com"

        # 1. Health
        s, body = http("GET", self.base + "/api/health")
        self.assertEqual(s, 200)
        self.assertEqual(body["status"], "ok")

        # 2. Register
        s, body = http("POST", self.base + "/api/auth/register",
                       {"email": email, "password": "strong-pass-123"})
        self.assertEqual(s, 201)
        token = body["access_token"]

        # 3. Me
        s, me = http("GET", self.base + "/api/me", token=token)
        self.assertEqual(s, 200)
        self.assertEqual(me["email"], email)

        # 4. Create 3 peers
        peer_ids = []
        for name in ("phone", "laptop", "router"):
            s, body = http("POST", self.base + "/api/peers", {"name": name}, token=token)
            self.assertEqual(s, 201)
            peer_ids.append(body["peer"]["id"])
            cfg = body["config"]
            self.assertIn("[Interface]", cfg)
            self.assertIn("[Peer]", cfg)
            self.assertIn("PrivateKey", cfg)
            self.assertIn("Endpoint", cfg)
            self.assertIn("AllowedIPs = 0.0.0.0/0, ::/0", cfg)
            self.assertIn("PresharedKey", cfg)

        # 5. List peers
        s, body = http("GET", self.base + "/api/peers", token=token)
        self.assertEqual(s, 200)
        self.assertEqual(len(body["peers"]), 3)
        ips = {p["allowed_ips"] for p in body["peers"]}
        self.assertEqual(len(ips), 3, "у всех пиров должны быть разные IP")
        # все IP — из 10.66.66.0/24, но не .1 (сервер)
        for ip in ips:
            self.assertTrue(ip.startswith("10.66.66."))
            self.assertNotEqual(ip, "10.66.66.1/32")

        # 6. Get peer with config
        s, body = http("GET", f"{self.base}/api/peers/{peer_ids[0]}", token=token)
        self.assertEqual(s, 200)
        self.assertIn("config", body)

        # 7. Delete one peer
        s, _ = http("DELETE", f"{self.base}/api/peers/{peer_ids[2]}", token=token)
        self.assertEqual(s, 200)
        s, body = http("GET", self.base + "/api/peers", token=token)
        self.assertEqual(len(body["peers"]), 2)

        # 8. Login снова
        s, body = http("POST", self.base + "/api/auth/login",
                       {"email": email, "password": "strong-pass-123"})
        self.assertEqual(s, 200)
        self.assertIn("session_token", body)

        # 9. Админ логинится, видит юзера
        s, body = http("POST", self.base + "/api/auth/login",
                       {"email": "e2e_admin@vpn.local", "password": "e2e-admin-pass"})
        self.assertEqual(s, 200)
        admin_token = body["access_token"]

        s, body = http("GET", self.base + "/api/admin/users", token=admin_token)
        self.assertEqual(s, 200)
        emails = [u["email"] for u in body["users"]]
        self.assertIn(email, emails)

        # 10. Статистика
        s, stats = http("GET", self.base + "/api/admin/stats", token=admin_token)
        self.assertEqual(s, 200)
        self.assertGreaterEqual(stats["peers"], 2)
        self.assertEqual(stats["mode"], "simulate")

        # 11. Серверный конфиг WireGuard
        s, cfg = http("GET", self.base + "/api/admin/config", token=admin_token)
        self.assertEqual(s, 200)
        self.assertIn("PrivateKey", cfg["conf"])
        self.assertIn("ListenPort", cfg["conf"])
        self.assertEqual(cfg["listen_port"], 51820)

        # 12. Аудит содержит наши действия
        s, audit = http("GET", self.base + "/api/admin/audit", token=admin_token)
        self.assertEqual(s, 200)
        actions = [a["action"] for a in audit["audit"]]
        self.assertIn("login", actions)
        self.assertIn("peer_create", actions)

        # 13. Нельзя получить админку с юзерским токеном
        s, _ = http("GET", self.base + "/api/admin/users", token=token)
        self.assertEqual(s, 403)

    def test_static_panel_served(self):
        s, _ = http("GET", self.base + "/")
        self.assertEqual(s, 200)


if __name__ == "__main__":
    unittest.main()
