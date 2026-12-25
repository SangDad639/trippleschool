@echo off
rem Shopee Affiliate Auto. Installs (or updates after a new version is extracted) and then starts.
rem The installer never touches data\, so accounts, Flow and phones stay after an update.
cd /d "%~dp0"
fc /b "requirements.txt" ".venv\requirements.installed" >nul 2>&1
if errorlevel 1 (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" start.py
if errorlevel 1 goto failed
goto :eof
:failed
pause
