@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1

set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "COMPOSE_PROJECT_NAME=zct"

echo 停止资产塔 Docker 容器...
cd /d "%ROOT%"
docker compose down
echo 完成。
pause
