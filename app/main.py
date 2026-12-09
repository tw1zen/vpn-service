# -*- coding: utf-8 -*-
"""Точка входа: python -m app.main"""
import logging

from .server import run

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

if __name__ == "__main__":
    run()
