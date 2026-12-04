@echo off
cd /d "%~dp0"

if not exist ".jwt-secret" (
    .venv-app\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))" > ".jwt-secret"
)

set /p ESTATEIQ_JWT_SECRET=<".jwt-secret"
set OMP_NUM_THREADS=2

start "EstateIQ Backend" cmd /k ".venv-app\Scripts\python.exe -B -m uvicorn backend.main:api --host 127.0.0.1 --port 8000"

start "EstateIQ Frontend" cmd /k "npm.cmd --prefix frontend run preview -- --host 127.0.0.1 --port 4173 --strictPort"

timeout /t 5 /nobreak >nul

start http://127.0.0.1:4173
