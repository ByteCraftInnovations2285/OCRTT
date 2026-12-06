@echo off
cd /d "%~dp0"

rem === share.bat: start the OCR app AND a public ngrok link in one go ===

rem OPTIONAL: paste your free ngrok domain here (ngrok dashboard > Domains),
rem e.g. set "NGROK_DOMAIN=your-name.ngrok-free.dev"  -> the link never changes.
set "NGROK_DOMAIN="

where ngrok >nul 2>nul
if errorlevel 1 (
    echo ngrok was not found. Do the one-time setup first:
    echo   1. winget install ngrok -s msstore
    echo   2. ngrok config add-authtoken YOUR_TOKEN
    echo Then restart your PC once and double-click share.bat again.
    pause
    exit /b 1
)

rem Pick Python: prefer venv312 in this folder or the parent folder
set "PY=python"
if exist "%~dp0venv312\Scripts\python.exe" set "PY=%~dp0venv312\Scripts\python.exe"
if exist "%~dp0..\venv312\Scripts\python.exe" set "PY=%~dp0..\venv312\Scripts\python.exe"

echo [1/2] Starting OCR backend with: %PY%
start "OCR Backend" cmd /k ""%PY%" main.py"

echo Waiting for the backend (first time can be slow because of the model)...
set /a TRIES=0

:wait
set /a TRIES+=1
if %TRIES% gtr 90 goto fail
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000 -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    timeout /t 2 /nobreak >nul
    goto wait
)

echo.
echo [2/2] Backend is ready! Starting ngrok...
echo Send the "Forwarding" https link below to your friends.
echo (Friends see an ngrok warning page first: they click "Visit Site".)
echo Keep this window AND the "OCR Backend" window open. Close both to stop sharing.
echo.

if defined NGROK_DOMAIN (
    ngrok http 8000 --url https://%NGROK_DOMAIN%
) else (
    ngrok http 8000
)

pause
exit

:fail
echo.
echo Backend did not start after about 3 minutes.
echo Look at the "OCR Backend" window for the error.
pause