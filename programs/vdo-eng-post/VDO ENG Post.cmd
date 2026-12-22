@echo off
setlocal
cd /d "%~dp0"
rem An update (launch.py) cannot rewrite this file while cmd.exe reads it: it leaves the new copy
rem beside it. Swap it in and run it; the block is parsed whole, so the move cannot break it.
if exist "%~f0.next" (
  move /y "%~f0.next" "%~f0" >nul && ( "%~f0" %* & exit /b )
  del "%~f0.next" >nul 2>&1
)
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
"%VDO_PYTHON%" -X utf8 launch.py --open %*
if not errorlevel 1 exit /b 0
:failed
echo Auto Motion Post could not start. See the error above.
pause
exit /b 1
