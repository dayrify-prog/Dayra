@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || python -m venv .venv
if not exist .venv\Scripts\python.exe (
  echo Python is not installed. Get it from https://www.python.org/downloads/ and tick "Add to PATH".
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install -q -r requirements.txt
.venv\Scripts\python -m playwright install chromium
.venv\Scripts\python -m adintel serve --open
pause
