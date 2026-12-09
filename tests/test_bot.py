# -*- coding: utf-8 -*-
"""Тесты логики Telegram-бота: мокаем вызовы Telegram API."""
import asyncio
import os
import sys
import tempfile
import unittest
import uuid

os.environ.setdefault("VPN_DB_PATH", tempfile.mktemp(suffix=".db"))
os.environ.setdefault("VPN_WG_SIMULATE", "1")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import repo  # noqa: E402
from app.bot import bot as tgbot  # noqa: E402


_sent = []
_orig_send_document = tgbot.send_document


def _mock_send_document(chat_id, filename, content):
    _sent.append((chat_id, filename, content))


tgbot.send_document = _mock_send_document


class TelegramLogicTests(unittest.TestCase):
    def setUp(self):
        repo.ensure_schema()
        self.email = f"tg_{uuid.uuid4().hex[:10]}@example.com"
        self.tg_id = 900000000 + int(uuid.uuid4().hex[:6], 16) % 99999999

    def run_cmd(self, text):
        return asyncio.run(tgbot.handle_command(self.tg_id, text))

    def test_start_unlinked(self):
        reply = self.run_cmd("/start")
        self.assertIsNotNone(reply)
        self.assertIn("Привет", reply)
        self.assertIn("/link", reply)

    def test_register_and_link(self):
        reply = self.run_cmd(f"/reg {self.email} pass123")
        self.assertIn("✅", reply)
        user = repo.find_user_by_email(self.email)
        self.assertIsNotNone(user)
        self.assertEqual(user["telegram_id"], self.tg_id)

    def test_link_wrong_password(self):
        repo.create_user(self.email, "right-pass")
        reply = self.run_cmd(f"/link {self.email} wrong")
        self.assertIn("❌", reply)

    def test_link_success(self):
        repo.create_user(self.email, "right-pass")
        reply = self.run_cmd(f"/link {self.email} right-pass")
        self.assertIn("✅", reply)
        user = repo.find_user_by_email(self.email)
        self.assertEqual(user["telegram_id"], self.tg_id)

    def test_peers_empty(self):
        repo.create_user(self.email, "pass1234")
        repo.link_telegram(repo.find_user_by_email(self.email)["id"], self.tg_id)
        reply = self.run_cmd("/peers")
        self.assertIn("нет", reply)

    def test_new_peer(self):
        repo.create_user(self.email, "pass1234")
        repo.link_telegram(repo.find_user_by_email(self.email)["id"], self.tg_id)
        _sent.clear()
        reply = self.run_cmd("/new phone")
        self.assertIsNone(reply)
        peers = repo.list_peers_for_user(repo.find_user_by_email(self.email)["id"])
        self.assertEqual(len(peers), 1)
        self.assertEqual(peers[0]["name"], "phone")
        # файл должен был быть отправлен с корректным конфигом
        self.assertEqual(len(_sent), 1)
        chat_id, filename, content = _sent[0]
        self.assertEqual(chat_id, self.tg_id)
        self.assertIn("[Interface]", content)
        self.assertIn("[Peer]", content)
        self.assertIn("PrivateKey", content)

    def test_unknown_command(self):
        reply = self.run_cmd("/абракадабра")
        self.assertIsNone(reply)

    def test_help(self):
        reply = self.run_cmd("/help")
        self.assertIn("Команды", reply)


if __name__ == "__main__":
    unittest.main()
