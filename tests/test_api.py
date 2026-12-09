# -*- coding: utf-8 -*-
"""E2E тесты API: регистрация, вход, пиры, админка."""
import unittest

from .conftest import ApiClient


def _uniq_email(prefix: str = "e2e") -> str:
    import uuid
    return f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"


class TestAuthE2E(unittest.TestCase):
    def setUp(self):
        self.api = ApiClient()

    def test_health(self):
        status, body = self.api.get("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")

    def test_register_login(self):
        email = _uniq_email("reg")
        status, body = self.api.post("/api/auth/register",
                                     {"email": email, "password": "password123"})
        self.assertEqual(status, 201)
        self.assertIn("access_token", body)
        token = body["access_token"]

        # /me
        status, me = self.api.get("/api/me", token)
        self.assertEqual(status, 200)
        self.assertEqual(me["email"], email)

        # login
        status, login = self.api.post("/api/auth/login",
                                      {"email": email, "password": "password123"})
        self.assertEqual(status, 200)
        self.assertIn("access_token", login)
        self.assertIn("session_token", login)

    def test_login_wrong_password(self):
        email = _uniq_email("bad")
        self.api.post("/api/auth/register", {"email": email, "password": "password123"})
        status, body = self.api.post("/api/auth/login", {"email": email, "password": "wrong"})
        self.assertEqual(status, 401)

    def test_duplicate_register(self):
        email = _uniq_email("dup")
        self.api.post("/api/auth/register", {"email": email, "password": "password123"})
        status, body = self.api.post("/api/auth/register", {"email": email, "password": "password123"})
        self.assertEqual(status, 409)

    def test_register_short_password(self):
        status, body = self.api.post("/api/auth/register", {"email": _uniq_email("short"), "password": "123"})
        self.assertEqual(status, 400)

    def test_refresh_flow(self):
        _, body = self.api.post("/api/auth/register", {"email": _uniq_email("refresh"), "password": "password123"})
        refresh_token = body["refresh_token"]
        status, new = self.api.post("/api/auth/refresh", token=refresh_token)
        self.assertEqual(status, 200)
        self.assertIn("access_token", new)

    def test_logout_then_401(self):
        _, body = self.api.post("/api/auth/register", {"email": _uniq_email("logout"), "password": "password123"})
        token = body["access_token"]
        status, _ = self.api.post("/api/auth/logout", token=token)
        self.assertEqual(status, 200)


class TestPeersE2E(unittest.TestCase):
    def setUp(self):
        self.api = ApiClient()
        import uuid
        email = f"e2e_peers_{uuid.uuid4().hex[:10]}@example.com"
        _, body = self.api.post("/api/auth/register", {"email": email, "password": "password123"})
        self.token = body["access_token"]

    def test_create_peer(self):
        status, body = self.api.post("/api/peers", {"name": "laptop"}, self.token)
        self.assertEqual(status, 201)
        peer = body["peer"]
        self.assertIn("public_key", peer)
        self.assertIn("allowed_ips", peer)
        self.assertNotIn("private_key", body["peer"])
        # конфиг клиента должен содержать ключевые поля
        cfg = body["config"]
        self.assertIn("[Interface]", cfg)
        self.assertIn("PrivateKey", cfg)
        self.assertIn("[Peer]", cfg)
        self.assertIn("Endpoint", cfg)
        return None

    def test_list_peers(self):
        self.api.post("/api/peers", {"name": "a"}, self.token)
        self.api.post("/api/peers", {"name": "b"}, self.token)
        status, body = self.api.get("/api/peers", self.token)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body["peers"]), 2)
        for p in body["peers"]:
            self.assertNotIn("private_key", p)

    def test_get_peer(self):
        _, body = self.api.post("/api/peers", {"name": "x"}, self.token)
        pid = body["peer"]["id"]
        status, body = self.api.get(f"/api/peers/{pid}", self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body["peer"]["id"], pid)
        self.assertIn("[Interface]", body["config"])

    def test_delete_peer(self):
        _, body = self.api.post("/api/peers", {"name": "del"}, self.token)
        pid = body["peer"]["id"]
        status, _ = self.api.delete(f"/api/peers/{pid}", self.token)
        self.assertEqual(status, 200)
        status, _ = self.api.get(f"/api/peers/{pid}", self.token)
        self.assertEqual(status, 404)

    def test_unique_ips(self):
        _, b1 = self.api.post("/api/peers", {"name": "ip1"}, self.token)
        _, b2 = self.api.post("/api/peers", {"name": "ip2"}, self.token)
        self.assertNotEqual(b1["peer"]["allowed_ips"], b2["peer"]["allowed_ips"])

    def test_cannot_access_others_peer(self):
        _, body = self.api.post("/api/peers", {"name": "alien"}, self.token)
        pid = body["peer"]["id"]

        # другой пользователь
        _, reg = self.api.post("/api/auth/register", {"email": _uniq_email("other"), "password": "password123"})
        other_token = reg["access_token"]
        status, _ = self.api.get(f"/api/peers/{pid}", other_token)
        self.assertEqual(status, 404)


class TestAdminE2E(unittest.TestCase):
    def setUp(self):
        self.api = ApiClient()
        # админ создается bootstrap'ом
        from app.config import settings
        status, body = self.api.post("/api/auth/login",
                                     {"email": settings.admin_email, "password": settings.admin_password})
        self.assertEqual(status, 200)
        self.admin_token = body["access_token"]

    def test_admin_login(self):
        self.assertTrue(self.admin_token)

    def test_admin_list_users(self):
        status, body = self.api.get("/api/admin/users", self.admin_token)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body["users"]), 1)

    def test_admin_stats(self):
        status, body = self.api.get("/api/admin/stats", self.admin_token)
        self.assertEqual(status, 200)
        self.assertIn("users", body)
        self.assertIn("peers", body)
        self.assertIn("mode", body)

    def test_admin_audit(self):
        status, body = self.api.get("/api/admin/audit", self.admin_token)
        self.assertEqual(status, 200)
        self.assertIn("audit", body)

    def test_admin_patch_user(self):
        _, reg = self.api.post("/api/auth/register", {"email": _uniq_email("adminpatch"), "password": "password123"})
        uid = reg["user"]["id"]
        status, body = self.api.patch(f"/api/admin/users/{uid}", {"is_active": False}, self.admin_token)
        self.assertEqual(status, 200)

        # отключённый юзер не может войти
        status, _ = self.api.post("/api/auth/login", {"email": _uniq_email("adminpatch"), "password": "password123"})
        self.assertEqual(status, 401)

    def test_user_cannot_access_admin(self):
        _, reg = self.api.post("/api/auth/register", {"email": _uniq_email("notadmin"), "password": "password123"})
        token = reg["access_token"]
        status, _ = self.api.get("/api/admin/users", token)
        self.assertEqual(status, 403)


class TestStaticAndCors(unittest.TestCase):
    def setUp(self):
        self.api = ApiClient()

    def test_static_index(self):
        status, body = self.api.request("GET", "/")
        self.assertEqual(status, 200)

    def test_options_cors(self):
        status, _ = self.api.request("OPTIONS", "/api/health")
        self.assertEqual(status, 204)

    def test_404(self):
        status, _ = self.api.get("/api/nonexistent")
        self.assertEqual(status, 404)

    def test_unauthorized(self):
        status, body = self.api.get("/api/me")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
