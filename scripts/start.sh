#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
[ -f .env ] || cp .env.example .env
export VPN_WG_SIMULATE="${VPN_WG_SIMULATE:-1}"
exec python3 -m app.main
