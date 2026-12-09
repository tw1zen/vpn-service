# -*- coding: utf-8 -*-
"""Единый запуск всех тестов: python run_tests.py"""
import subprocess
import sys

MODULES = [
    "tests.test_crypto",
    "tests.test_api",
    "tests.test_bot",
    "tests.test_e2e",
]

if __name__ == "__main__":
    cmd = [sys.executable, "-m", "unittest", *MODULES, "-v" if "-v" in sys.argv else None]
    cmd = [c for c in cmd if c]
    sys.exit(subprocess.call(cmd))
