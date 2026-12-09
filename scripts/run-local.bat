@echo off
REM Локальный запуск VPN Service (симуляция WireGuard)
cd /d "%~dp0.."
if not exist .env copy .env.example .env
set VPN_WG_SIMULATE=1
set VPN_DB_PATH=%~dp0..\vpn.db
python -m app.main
