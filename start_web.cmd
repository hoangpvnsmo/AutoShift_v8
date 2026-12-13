@echo off
cd /d "%~dp0"
echo AutoShift Web - http://127.0.0.1:8008
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run_web.py
) else (
    python run_web.py
)
if errorlevel 1 pause
