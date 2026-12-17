@echo off
setlocal
cd /d "%~dp0"
set "VDO_PYTHON=.venv\Scripts\python.exe"
if exist "%VDO_PYTHON%" (
    "%VDO_PYTHON%" -X utf8 -c "import start" >nul 2>&1
    if not errorlevel 1 goto launch
    goto install
)
set "VDO_PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%VDO_PYTHON%" (
    "%VDO_PYTHON%" -X utf8 -c "import start" >nul 2>&1
    if not errorlevel 1 goto launch
)
:install
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 goto failed
set "VDO_PYTHON=.venv\Scripts\python.exe"
:launch
"%VDO_PYTHON%" -X utf8 start.py --open
if not errorlevel 1 exit /b 0
:failed
echo VDO ENG Post could not start. See the error above.
pause
exit /b 1
