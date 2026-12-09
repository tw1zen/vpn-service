#!/usr/bin/env bash
# Запуск всех тестов VPN Service
set -e
cd "$(dirname "$0")/.."

echo "== Crypto tests =="
python -m unittest tests.test_crypto -v

echo "== API E2E tests =="
python -m unittest tests.test_api -v

echo "== Telegram bot tests =="
python -m unittest tests.test_bot -v

echo "== Full E2E (real server process) =="
python -m unittest tests.test_e2e -v

echo
echo "ALL TESTS PASSED"
