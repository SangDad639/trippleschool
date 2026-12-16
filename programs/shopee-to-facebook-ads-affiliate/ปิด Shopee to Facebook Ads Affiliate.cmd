@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -Command "$listener=Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8862 -State Listen -ErrorAction SilentlyContinue; if ($listener) { $app=Get-CimInstance Win32_Process -Filter ('ProcessId = '+$listener.OwningProcess); if ($app.Name -in ('python.exe','pythonw.exe') -and $app.CommandLine -match '\bstart[.]py\W*(?:--quiet)?$') { $result=Invoke-RestMethod 'http://127.0.0.1:8862/jobs' -TimeoutSec 3; if ($result.application -eq 'affiliate-studio') { Stop-Process -Id $app.ProcessId } } }"
