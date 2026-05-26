@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1

set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "COMPOSE_PROJECT_NAME=zct"

echo ========================================
echo   资产塔 — Docker 启动
echo ========================================
echo.

where docker >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 Docker，请先安装 Docker Desktop
    echo https://www.docker.com/products/docker-desktop/
    goto :end
)

docker info >nul 2>&1
if errorlevel 1 (
    echo [错误] Docker 未运行，请先启动 Docker Desktop
    goto :end
)

if not exist "%ROOT%\backend\.env" (
    if exist "%ROOT%\backend\.env.example" (
        copy /Y "%ROOT%\backend\.env.example" "%ROOT%\backend\.env" >nul
        echo [提示] 已创建 backend\.env，请填写 TR_PHONE / TR_PIN 等配置
    ) else (
        echo [错误] 缺少 backend\.env
        goto :end
    )
)

if not exist "%ROOT%\backend\data" mkdir "%ROOT%\backend\data"
if not exist "%ROOT%\backend\data\tr" mkdir "%ROOT%\backend\data\tr"

echo [1/2] 构建并启动容器...
cd /d "%ROOT%"
docker compose up -d --build
if errorlevel 1 goto :fail

echo.
echo [2/2] 等待服务就绪...
timeout /t 5 /nobreak >nul

echo.
echo ========================================
echo   启动完成
echo ========================================
echo   前端:  http://localhost:3000
echo   后端:  http://localhost:8000
echo   健康:  http://localhost:8000/health
echo.
echo   查看日志: docker compose logs -f
echo   停止服务: docker-stop.bat
echo ========================================
goto :end

:fail
echo [错误] Docker 启动失败，请运行: docker compose logs

:end
pause
