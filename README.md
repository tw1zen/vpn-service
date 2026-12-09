# 🔒 VPN Service

Полноценный self-hosted VPN-сервис: **WireGuard + API + веб-панель + Telegram-бот**.

## Возможности
- ✅ **WireGuard VPN** — генерация ключей, выдача IP, конфиги для клиентов
- ✅ **Авторизация** — регистрация, JWT + сессии, роли (user/admin)
- ✅ **Веб-панель** — управление конфигами, копирование/скачивание .conf
- ✅ **Telegram-бот** — регистрация, выдача конфигов файлом
- ✅ **Админка** — статистика, аудит, блокировка пользователей
- ✅ **Тесты** — 45 штук: криптография, API, бот, полный E2E
- ✅ **Деплой** — VPS (systemd) и Docker

## Стек (без внешних зависимостей!)
- **Python 3.11+** — только стандартная библиотека
- **X25519** — чистая реализация RFC 7748 (для ключей WireGuard)
- **JWT HS256** — своя реализация
- **PBKDF2** — хэширование паролей (200k итераций)
- **SQLite** (WAL) — хранилище
- **http.server** — асинхронный API-сервер
- **Telegram Bot API** — прямой HTTP

## Быстрый старт (локально, Windows)

```bash
cd vpn-service
copy .env.example .env
set VPN_WG_SIMULATE=1
python -m app.main
# → http://127.0.0.1:8000
```

Админ по умолчанию: `admin@vpn.local` / `admin123` (см. `.env`)

## Тесты

```bash
python -m unittest tests.test_crypto tests.test_api tests.test_bot tests.test_e2e
# OK — 45 tests
```

## Деплой на VPS (Ubuntu 22.04+)

### Вариант 1: скрипт (рекомендуется)

```bash
# на сервере:
git clone <ваш-репо> vpn-service && cd vpn-service
sudo bash scripts/install-vps.sh
```

Скрипт автоматически:
- ставит `wireguard-tools`, python3, sqlite3, ufw
- создаёт системного пользователя, каталоги
- генерирует `.env` со случайным JWT-секретом и паролем админа
- создаёт ключи WireGuard сервера
- настраивает IP forwarding, NAT, firewall
- ставит systemd-сервисы: `vpn-api`, `vpn-bot`, `wg-quick@wg0`
- проверяет работоспособность

После установки:
- **Панель**: `http://YOUR_IP:8000/`
- **API**: `http://YOUR_IP:8000/api/health`
- **WireGuard**: UDP `51820`
- **Админ**: пароль показывается в конце установки (или `cat /opt/vpn-service/.env`)

### Вариант 2: Docker

```bash
cp .env.example .env   # отредактируйте
docker compose up -d
# с ботом: docker compose --profile bot up -d
```

## Telegram-бот

1. Создайте бота через [@BotFather](https://t.me/BotFather) → получите токен
2. В `.env` укажите `VPN_TELEGRAM_TOKEN=123456:ABC-DEF...`
3. Перезапустите: `sudo systemctl restart vpn-bot`

Команды бота:
```
/start — приветствие
/reg email password — регистрация
/link email password — привязка аккаунта
/peers — список конфигов
/new имя — создать конфиг (придёт файлом)
/del peer_id — удалить
/help — помощь
```

## Клиент: как подключиться

1. В веб-панели: **+ Новый конфиг** → скачать `.conf`
2. Или в боте: `/new phone`
3. Импортируйте в WireGuard-клиент:
   - [Windows/macOS/Linux](https://www.wireguard.com/install/)
   - Android / iOS — official app

## Архитектура

```
Клиент (WireGuard) ←→ UDP 51820 ←→ wg0 (сервер) ←→ NAT → интернет
                        ↑
Панель/API ←→ HTTP 8000 ←→ app.main ←→ SQLite ←→ peers/users
                        ↑
Telegram ←→ Bot API ←→ app.bot ─┘
```

## Структура проекта

```
vpn-service/
├── app/
│   ├── main.py            # точка входа
│   ├── server.py          # HTTP-сервер + роутер
│   ├── api.py             # роуты API
│   ├── db.py              # SQLite + миграции
│   ├── repo.py            # доступ к данным
│   ├── wg.py              # WireGuard (ключи, IP, конфиги)
│   ├── config.py          # настройки из .env
│   ├── crypto_lib/
│   │   ├── curve25519.py  # X25519 (RFC 7748, чистый Python)
│   │   └── crypto.py      # JWT + PBKDF2
│   └── bot/
│       └── bot.py         # Telegram-бот
├── web/                   # панель (HTML/CSS/JS)
├── tests/                 # 45 тестов
├── scripts/
│   ├── install-vps.sh     # установка на Ubuntu
│   ├── run_tests.sh
│   └── start.sh / run-local.bat
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

## Безопасность
- Пароли: PBKDF2-SHA256, 200 000 итераций, соль на пользователя
- Токены: JWT HS256 + session-токены в БД
- Приватные ключи никогда не возвращаются в API (только в .conf по запросу)
- Секреты в `.env`, `.env` в `.gitignore`
- Rate limiting: рекомендую nginx + fail2ban для прод-использования

## Переменные окружения (`.env`)

| Переменная | Описание | По умолчанию |
|---|---|---|
| `VPN_SECRET_KEY` | JWT секрет (обязательно менять!) | dev-secret |
| `VPN_ADMIN_EMAIL` / `VPN_ADMIN_PASSWORD` | начальный админ | admin@vpn.local |
| `VPN_WG_HOST` | публичный IP сервера | 127.0.0.1 |
| `VPN_WG_PORT` | UDP-порт WireGuard | 51820 |
| `VPN_WG_SUBNET` | подсеть пиров | 10.66.66.0/24 |
| `VPN_WG_SIMULATE` | 1 = без реального wg (dev) | 1 |
| `VPN_TELEGRAM_TOKEN` | токен бота | пусто |

## Лицензия
MIT
