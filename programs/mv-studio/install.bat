@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 install.py
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo ไม่พบ Python - ติดตั้งจาก https://www.python.org/downloads/ ^(ติ๊ก Add python.exe to PATH^) แล้วดับเบิลคลิก install.bat ใหม่
  ) else (
    python install.py
  )
)
pause
