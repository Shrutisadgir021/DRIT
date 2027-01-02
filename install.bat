@echo off
rem DR-Intelligence installer for Windows: checks Docker, starts the stack, waits until the API is healthy.
rem Linux and macOS: use install.sh. Step-by-step guide and logins: RUN_GUIDE.md.
setlocal
cd /d "%~dp0"

set "PORT=%DRI_PORT%"
if "%PORT%"=="" set "PORT=8000"
set "HEALTH_URL=http://127.0.0.1:%PORT%/api/health"

where docker >nul 2>&1
if errorlevel 1 (
    echo ERROR: docker is not installed. Install Docker Desktop ^(RUN_GUIDE.md section 1^).
    goto :fail
)
docker info >nul 2>&1
if errorlevel 1 (
    echo ERROR: Docker is installed but not running. Start Docker Desktop, wait for "Engine running", then try again.
    goto :fail
)
docker compose version >nul 2>&1
if errorlevel 1 (
    echo ERROR: the Docker Compose plugin is missing ^("docker compose version" failed^).
    goto :fail
)

echo Building and starting the stack (the first build takes a few minutes)...
docker compose up -d --build
if errorlevel 1 (
    echo ERROR: "docker compose up -d --build" failed.
    goto :fail
)

echo Waiting for %HEALTH_URL% (up to 300 s)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$deadline = (Get-Date).AddSeconds(300); while ((Get-Date) -lt $deadline) { try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri $env:HEALTH_URL).StatusCode -eq 200) { exit 0 } } catch { }; Start-Sleep -Seconds 5 }; exit 1"
if errorlevel 1 (
    docker compose ps
    echo ERROR: the API did not become healthy within 300 s. Check "docker compose logs api".
    goto :fail
)

echo.
echo DR-Intelligence is running.
echo   Dashboard   http://127.0.0.1:%PORT%
echo   API docs    http://127.0.0.1:%PORT%/docs
echo   Grafana     http://127.0.0.1:3000
echo   Prometheus  http://127.0.0.1:9090
echo.
echo Logins: see RUN_GUIDE.md section 3. Stop with "docker compose stop".
endlocal
exit /b 0

:fail
echo See RUN_GUIDE.md section 8 (Troubleshooting).
endlocal
exit /b 1
