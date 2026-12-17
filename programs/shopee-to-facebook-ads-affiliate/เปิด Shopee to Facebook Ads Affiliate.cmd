@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set "EXE=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not exist "%EXE%" set "EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "EXE=%~dp0.venv\Scripts\python.exe"
"%EXE%" start.py
if errorlevel 1 pause
