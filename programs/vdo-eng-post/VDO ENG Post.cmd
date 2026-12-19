@echo off
setlocal
cd /d "%~dp0"
set "VDO_PYTHON=.venv\Scripts\python.exe"
if exist "%VDO_PYTHON%" goto check
set "VDO_PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%VDO_PYTHON%" goto check
:install
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 goto failed
set "VDO_PYTHON=.venv\Scripts\python.exe"
goto launch
:check
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -CheckPython "%VDO_PYTHON%"
if "%ERRORLEVEL%"=="2" goto install
if errorlevel 1 goto failed
:launch
"%VDO_PYTHON%" -X utf8 start.py --open
if not errorlevel 1 exit /b 0
:failed
echo Auto Motion Post could not start. See the error above.
pause
exit /b 1
