@echo off
cd /d "%~dp0"
rem An update (updater.py) cannot rewrite this file while cmd.exe reads it: it leaves the new copy
rem beside it. Swap it in and run it; the block is parsed whole, so the move cannot break it.
if exist "%~f0.next" (
  move /y "%~f0.next" "%~f0" >nul && ( "%~f0" %* & exit /b )
  del "%~f0.next" >nul 2>&1
)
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
