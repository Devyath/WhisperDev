@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Not installed yet. Double-click Install.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe dictate.py
pause
