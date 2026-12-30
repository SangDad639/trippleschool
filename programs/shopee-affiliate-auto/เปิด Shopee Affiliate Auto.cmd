@echo off
title Shopee Affiliate Auto
rem Shopee Affiliate Auto. Installs (or updates after a new version is extracted) and then starts.
rem The installer never touches data\, so accounts, Flow and phones stay after an update.
cd /d "%~dp0"
rem An update (updater.py) cannot rewrite this file while cmd.exe reads it: it leaves the new copy
rem beside it. Swap it in and run it; the block is parsed whole, so the move cannot break it.
if exist "%~f0.next" (
  move /y "%~f0.next" "%~f0" >nul && ( "%~f0" %* & exit /b )
  del "%~f0.next" >nul 2>&1
)
rem An update that was cut off (the computer went off) is undone first. See updater.py, recover().
if exist "build\update.incomplete" (
  ".venv\Scripts\python.exe" updater.py --recover
  if errorlevel 1 goto failed
)
rem Install when the packages changed, or when the Python behind .venv is gone (removed, or the folder moved).
set "NEEDED="
rem The installer is still working on this folder: install.ps1 then says so in Thai and stops.
if exist "build\setup.lock" (
  2>nul ( >>"build\setup.lock" (call ) ) || set "NEEDED=1"
)
fc /b "requirements.txt" ".venv\requirements.installed" >nul 2>&1 || set "NEEDED=1"
".venv\Scripts\python.exe" -c "" >nul 2>&1 || set "NEEDED=1"
if defined NEEDED (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" start.py %*
if errorlevel 1 goto failed
goto :eof
:failed
pause
