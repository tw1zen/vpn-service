#!/usr/bin/env bash
# ============================================================
#  VPN Service — установка на VPS (Ubuntu 22.04/24.04)
#  Запуск: sudo bash scripts/install-vps.sh
# ============================================================
set -euo pipefail

GREEN="\033[0;32m"; RED="\033[0;31m"; YELLOW="\033[1;33m"; NC="\033[0m"
info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

[ "$EUID" -eq 0 ] || error "Запустите с sudo: sudo bash scripts/install-vps.sh"

# ---------- Параметры ----------
APP_DIR="${APP_DIR:-/opt/vpn-service}"
SERVICE_USER="${SERVICE_USER:-vpnsvc}"
DATA_DIR="/var/lib/vpn-service"
WG_IFACE="wg0"

# ---------- Проверки ----------
command -v python3 >/dev/null || error "python3 не найден"
SERVER_IP=$(curl -fsS4 https://ifconfig.me 2>/dev/null || \
            curl -fsS4 https://api.ipify.org 2>/dev/null || \
            hostname -I | awk "{print \$1}")
[ -n "$SERVER_IP" ] || error "Не удалось определить публичный IP"
info "Публичный IP: $SERVER_IP"

# ---------- Системные пакеты ----------
info "Установка системных пакетов (wireguard-tools, python3, sqlite3)..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq wireguard-tools python3 python3-venv python3-pip \
    sqlite3 curl ufw >/dev/null

# ---------- Сервис-пользователь ----------
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    info "Создаю системного пользователя $SERVICE_USER"
    useradd --system --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi

# ---------- Файлы ----------
info "Копирую приложение в $APP_DIR"
mkdir -p "$APP_DIR"
rsync -a --exclude .venv --exclude __pycache__ --exclude "*.db*" \
      --exclude wg_configs --exclude .git ./ "$APP_DIR"/
cd "$APP_DIR"

# venv не нужен — всё на stdlib, но каталог для данных нужен
mkdir -p "$DATA_DIR"
chown -R "$SERVICE_USER":"$SERVICE_USER" "$DATA_DIR"

# ---------- .env ----------
if [ ! -f .env ]; then
    info "Генерирую .env"
    SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    ADMIN_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(12))")
    cat > .env <<EOF
VPN_ENV=production
VPN_DB_PATH=$DATA_DIR/vpn.db
VPN_SECRET_KEY=$SECRET
VPN_WG_INTERFACE=$WG_IFACE
VPN_WG_HOST=$SERVER_IP
VPN_WG_PORT=51820
VPN_WG_SUBNET=10.66.66.0/24
VPN_WG_DNS=1.1.1.1, 1.0.0.1
VPN_WG_CONFIG_DIR=/etc/wireguard
VPN_WG_SIMULATE=0
VPN_ADMIN_EMAIL=admin@vpn.local
VPN_ADMIN_PASSWORD=$ADMIN_PASS
VPN_TELEGRAM_TOKEN=
VPN_TELEGRAM_ADMIN_IDS=
VPN_HOST=0.0.0.0
VPN_PORT=8000
EOF
    echo -e "${YELLOW}==============================================${NC}"
    echo -e "${YELLOW} Админ: admin@vpn.local / $ADMIN_PASS ${NC}"
    echo -e "${YELLOW} Сохрани пароль! Показать: cat $APP_DIR/.env ${NC}"
    echo -e "${YELLOW}==============================================${NC}"
else
    warn ".env уже существует, не трогаю"
fi

# ---------- WireGuard ----------
info "Настраиваю WireGuard ($WG_IFACE)"
WG_CONF="/etc/wireguard/$WG_IFACE.conf"
if [ ! -f "$WG_CONF" ]; then
    # Сгенерируем ключи через наш сервис (чистый Python X25519)
    export VPN_WG_CONFIG_DIR=/etc/wireguard VPN_WG_INTERFACE=$WG_IFACE VPN_WG_PORT=51820
    sudo -u root python3 - <<PYEOF
from app import wg
priv, pub = wg.ensure_server_keys()
print("Server public key:", pub)
PYEOF
else
    warn "WireGuard конфиг уже есть"
fi

chmod 660 /etc/wireguard/*.conf && chown root:vpnsvc /etc/wireguard/*.conf
chmod 770 /etc/wireguard && chown root:vpnsvc /etc/wireguard

# ---------- sysctl ----------
info "Включаю IP forwarding"
cat > /etc/sysctl.d/99-vpn-service.conf <<EOF
net.ipv4.ip_forward=1
net.ipv6.conf.all.forwarding=1
EOF
sysctl --system >/dev/null

# ---------- Firewall ----------
if command -v ufw >/dev/null; then
    info "Настройка UFW"
    ufw allow 51820/udp comment "WireGuard" >/dev/null 2>&1 || true
    ufw allow 8000/tcp comment "VPN API" >/dev/null 2>&1 || true
    ufw allow 22/tcp comment "SSH" >/dev/null 2>&1 || true
    yes | ufw enable >/dev/null 2>&1 || true
fi

# iptables NAT (сохраняется через wg-quick PostUp/PostDown)
# Обновим [Interface] секцию серверного конфига
if ! grep -q PostUp "$WG_CONF"; then
    info "Добавляю NAT-правила в $WG_CONF"
    python3 - <<PYEOF
import pathlib
p = pathlib.Path("$WG_CONF")
s = p.read_text()
SUBNET = "10.66.66.0/24"
WAN_IF = "$(ip route show default | awk "{print \$5}" | head -n1)"
if "PostUp" not in s:
    s = s.replace(
        "[Interface]",
        "[Interface]\n"
        f"PostUp = iptables -t nat -A POSTROUTING -s {SUBNET} ! -o {WAN_IF} -j MASQUERADE; iptables -A FORWARD -i %i -j ACCEPT\n"
        f"PostDown = iptables -t nat -D POSTROUTING -s {SUBNET} ! -o {WAN_IF} -j MASQUERADE; iptables -D FORWARD -i %i -j ACCEPT\n",
    )
    p.write_text(s)
    print("NAT добавлен, интерфейс:", WAN_IF)
PYEOF
fi

# ---------- systemd ----------
info "Создаю systemd-сервис vpn-api"
cat > /etc/systemd/system/vpn-api.service <<EOF
[Unit]
Description=VPN Service API (WireGuard management)
After=network-online.target wg-quick@wg0.service
Wants=network-online.target
PartOf=wg-quick@wg0.service

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=/usr/bin/python3 -m app.main
Restart=always
RestartSec=3
# доступ к wg для управления пирами
AmbientCapabilities=CAP_NET_ADMIN
CapabilityBoundingSet=CAP_NET_ADMIN
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=$DATA_DIR /etc/wireguard

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/vpn-bot.service <<EOF
[Unit]
Description=VPN Service Telegram Bot
After=network-online.target vpn-api.service
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=/usr/bin/python3 -m app.bot
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload

# ---------- Запуск ----------
info "Поднимаю wg0"
systemctl enable --now wg-quick@wg0 2>/dev/null || wg-quick up "$WG_IFACE" || true

info "Запускаю vpn-api"
systemctl enable --now vpn-api
systemctl restart vpn-api

# бот — только если есть токен
if grep -q "VPN_TELEGRAM_TOKEN=." .env; then
    info "Запускаю vpn-bot"
    systemctl enable --now vpn-bot
    systemctl restart vpn-bot
else
    warn "VPN_TELEGRAM_TOKEN пуст — бот не запущен"
fi

# ---------- Проверка ----------
sleep 2
if curl -fsS "http://127.0.0.1:8000/api/health" >/dev/null; then
    info "✅ API жив: http://$SERVER_IP:8000"
else
    error "API не поднялся, смотрите: journalctl -u vpn-api -n 50"
fi

if wg show "$WG_IFACE" >/dev/null 2>&1; then
    info "✅ WireGuard работает:"
    wg show "$WG_IFACE" | head -5
else
    warn "wg0 не поднялся, проверьте: systemctl status wg-quick@wg0"
fi

echo
info "=========================================="
info " Готово!"
info " API:       http://$SERVER_IP:8000"
info " Панель:    http://$SERVER_IP:8000/"
info " Админ:     admin@vpn.local (пароль в .env)"
info " WireGuard: порт 51820/udp, iface $WG_IFACE"
info "=========================================="
