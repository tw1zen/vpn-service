# -*- coding: utf-8 -*-
"""Конфигурация приложения (из переменных окружения)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


class Settings:
    def __init__(self) -> None:
        self.app_name: str = _env("VPN_APP_NAME", "VPN Service")
        self.environment: str = _env("VPN_ENV", "development")

        # Хранилище
        self.database_path: str = _env("VPN_DB_PATH", str(BASE_DIR / "vpn.db"))

        # JWT
        self.secret_key: str = _env("VPN_SECRET_KEY", "dev-secret-change-me")
        self.access_token_expire_minutes: int = int(
            _env("VPN_ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
        )
        self.refresh_token_expire_days: int = int(
            _env("VPN_REFRESH_TOKEN_EXPIRE_DAYS", "30")
        )

        # WireGuard
        self.wg_interface: str = _env("VPN_WG_INTERFACE", "wg0")
        self.wg_host: str = _env("VPN_WG_HOST", "127.0.0.1")
        self.wg_port: int = int(_env("VPN_WG_PORT", "51820"))
        self.wg_subnet: str = _env("VPN_WG_SUBNET", "10.66.66.0/24")
        self.wg_dns: str = _env("VPN_WG_DNS", "1.1.1.1, 1.0.0.1")
        self.wg_config_dir: str = _env("VPN_WG_CONFIG_DIR", str(BASE_DIR / "wg_configs"))
        self.wg_simulate: bool = _env("VPN_WG_SIMULATE", "1") == "1"

        # Админ
        self.admin_email: str = _env("VPN_ADMIN_EMAIL", "admin@vpn.local")
        self.admin_password: str = _env("VPN_ADMIN_PASSWORD", "admin123")

        # Telegram
        self.telegram_token: str = _env("VPN_TELEGRAM_TOKEN", "")
        self.telegram_admin_ids: str = _env("VPN_TELEGRAM_ADMIN_IDS", "")

        # Слушающий адрес API
        self.host: str = _env("VPN_HOST", "0.0.0.0")
        self.port: int = int(_env("VPN_PORT", "8000"))

    @property
    def telegram_admins(self) -> set[int]:
        out: set[int] = set()
        for chunk in self.telegram_admin_ids.split(","):
            chunk = chunk.strip()
            if chunk and chunk.isdigit():
                out.add(int(chunk))
        return out


settings = Settings()
