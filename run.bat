@echo off
cd /d "%~dp0"

rem Chon Python: uu tien venv312 trong thu muc nay hoac thu muc cha
set "PY=python"
if exist "%~dp0venv312\Scripts\python.exe" set "PY=%~dp0venv312\Scripts\python.exe"
if exist "%~dp0..\venv312\Scripts\python.exe" set "PY=%~dp0..\venv312\Scripts\python.exe"

echo Starting OCR Backend with: %PY%
start "OCR Backend" cmd /k ""%PY%" main.py"

echo Waiting for FastAPI (lan dau co the lau vi phai tai model)...
set /a TRIES=0

:wait
set /a TRIES+=1
if %TRIES% gtr 90 goto fail
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000 -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    timeout /t 2 /nobreak >nul
    goto wait
)

echo Backend is ready!
start "" http://127.0.0.1:8000
exit

:fail
echo.
echo Backend khong khoi dong duoc sau khoang 3 phut.
echo Xem cua so "OCR Backend" de biet loi (thieu thu vien, trung cong 8000...).
pause