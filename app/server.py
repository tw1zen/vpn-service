from typing import Optional
# -*- coding: utf-8 -*-
"""Мини-HTTP-фреймворк поверх http.server — роутер, JSON, авторизация, CORS."""
import json
import logging
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .config import settings
from . import db
from .repo import audit, find_session

log = logging.getLogger("vpn.http")


class Request:
    def __init__(self, handler: BaseHTTPRequestHandler) -> None:
        self.handler = handler
        parsed = urlparse(handler.path)
        self.path = parsed.path
        self.query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        self.method = handler.command.upper()
        self.headers = {k.lower(): v for k, v in handler.headers.items()}

        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        self.body = body
        self.json: dict = {}
        if body:
            try:
                self.json = json.loads(body)
            except Exception:
                self.json = {}
        self.user = None
        self.session_token = None


class Response:
    def __init__(self, body=None, status: int = 200, headers: Optional[dict] = None) -> None:
        self.body = body
        self.status = status
        self.headers = headers or {}

    @staticmethod
    def json(data, status: int = 200) -> "Response":
        return Response(data, status, {"Content-Type": "application/json; charset=utf-8"})


_ROUTES: list = []


def route(method: str, path: str):
    def deco(fn):
        _ROUTES.append((method.upper(), path, fn))
        return fn
    return deco


def _match(pattern: str, path: str) -> Optional[dict]:
    """Сопоставление /api/users/{id} с /api/users/5 -> {'id': '5'}"""
    pp = [s for s in pattern.split("/") if s]
    xp = [s for s in path.split("/") if s]
    if len(pp) != len(xp):
        return None
    params = {}
    for p, x in zip(pp, xp):
        if p.startswith("{") and p.endswith("}"):
            params[p[1:-1]] = x
        elif p != x:
            return None
    return params


def _apply_cors(handler) -> None:
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
    handler.send_header("Access-Control-Max-Age", "86400")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log.info("%s %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes, ctype: str, extra: Optional[dict] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        _apply_cors(self)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self) -> None:
        req = Request(self)

        if req.method == "OPTIONS":
            self._send(204, b"", "text/plain")
            return

        # статика из /web
        if req.method == "GET" and not req.path.startswith("/api/"):
            self._serve_static(req.path)
            return

        for method, pattern, fn in _ROUTES:
            if method != req.method:
                continue
            params = _match(pattern, req.path)
            if params is None:
                continue
            try:
                resp = fn(req, **params)
                if not isinstance(resp, Response):
                    resp = Response.json(resp)
            except HttpError as e:
                resp = Response.json({"error": e.message, "detail": e.detail}, e.status)
            except Exception as e:
                log.exception("handler error: %s", req.path)
                resp = Response.json({"error": "internal_error", "detail": str(e)}, 500)
            body = json.dumps(resp.body, ensure_ascii=False).encode("utf-8")
            self._send(resp.status, body, resp.headers.get("Content-Type", "application/json; charset=utf-8"),
                       resp.headers)
            return

        self._send(404, b'{"error":"not_found"}', "application/json; charset=utf-8")

    def _serve_static(self, path: str) -> None:
        from pathlib import Path
        web_dir = Path(__file__).parent.parent / "web"
        if path in ("/", ""):
            path = "/index.html"
        file_path = (web_dir / path.lstrip("/")).resolve()
        try:
            file_path.relative_to(web_dir.resolve())
        except ValueError:
            self._send(403, b"forbidden", "text/plain")
            return
        if not file_path.exists() or not file_path.is_file():
            self._send(404, b"not found", "text/plain")
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }.get(file_path.suffix, "application/octet-stream")
        body = file_path.read_bytes()
        self._send(200, body, ctype)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _handle


class HttpError(Exception):
    def __init__(self, status: int, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.detail = detail


def start_server(host: Optional[str] = None, port: Optional[int] = None) -> ThreadingHTTPServer:
    from . import api as _api  # noqa: F401  — регистрирует роуты
    db.init_db()
    host = host if host is not None else settings.host
    port = port if port is not None else settings.port
    server = ThreadingHTTPServer((host, port), Handler)
    log.info("HTTP listening on %s:%s", server.server_address[0], server.server_address[1])
    return server


def run() -> None:
    from .repo import bootstrap_admin, ensure_schema
    ensure_schema()
    bootstrap_admin(settings.admin_email, settings.admin_password)
    server = start_server()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

