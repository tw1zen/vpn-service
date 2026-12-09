# VPN Service — образ на чистом Python (stdlib), без pip-зависимостей
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        wireguard-tools iproute2 iptables curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app/ ./app/
COPY web/ ./web/

ENV VPN_ENV=production \
    VPN_DB_PATH=/data/vpn.db \
    VPN_WG_CONFIG_DIR=/etc/wireguard \
    VPN_WG_SIMULATE=0 \
    VPN_HOST=0.0.0.0 \
    VPN_PORT=8000

VOLUME ["/data", "/etc/wireguard"]
EXPOSE 8000 8000/udp 51820/udp

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["python", "-m", "app.main"]
