@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import httpx, PIL, playwright, websockets, pydantic_settings" >nul 2>&1
  if not errorlevel 1 goto launch
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 goto end
:launch
".venv\Scripts\python.exe" start.py
:end
if errorlevel 1 pause
