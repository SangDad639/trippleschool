"""Start the app's server so it outlives whatever started it.

An AI app (Codex …) runs its commands inside a Windows job that kills everything in it when the AI window
closes or restarts. A server started there died with it, and the page beside the AI could not connect until
someone started the app again (which also opened the customer's browser). Breaking away from the job is not
enough: the venv's python.exe puts the real interpreter in a job of its own, and breaking away leaves only
that one (measured 2026-12-23). So Windows itself starts the server, through WMI: a process WMI creates is
in no job of ours. If WMI cannot, the server starts the old way, as our child.
"""
import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path

WMI_TIMEOUT_S = 60

# Win32_Process.Create starts the program in the user's session with the environment we pass, hidden.
_WMI_START = r'''
$a = Get-Content -LiteralPath $env:OUTSIDE_JOB_REQUEST -Raw -Encoding UTF8 | ConvertFrom-Json
$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{
    ShowWindow = [uint16]0; EnvironmentVariables = [string[]]$a.env }
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = [string]$a.command; CurrentDirectory = [string]$a.cwd; ProcessStartupInformation = $startup }
if ($r.ReturnValue -ne 0) { throw ("Win32_Process.Create " + $r.ReturnValue) }
$r.ProcessId
'''


def start(args, *, cwd, env=None, log=None):
    """Start args hidden and on its own; return its process id. Output goes to log when given."""
    env = dict(os.environ if env is None else env)
    try:
        return _start_by_wmi(args, cwd, env, log)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logging.warning("Starting outside the job failed, starting as a child: %s", exc)
    output = open(log, "ab") if log else subprocess.DEVNULL
    try:
        return subprocess.Popen(
            [str(a) for a in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT if log else subprocess.DEVNULL, close_fds=True,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP).pid
    finally:
        if log:
            output.close()


def _start_by_wmi(args, cwd, env, log):
    command = subprocess.list2cmdline([str(a) for a in args])
    if log:
        command = f'cmd.exe /d /s /c "{command} >> "{log}" 2>&1"'
    request = {"command": command, "cwd": str(cwd), "env": [f"{k}={v}" for k, v in env.items()]}
    with tempfile.TemporaryDirectory(prefix="outside-job-") as folder:
        path = Path(folder) / "request.json"
        path.write_text(json.dumps(request), encoding="utf-8")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
             _WMI_START], env=dict(os.environ, OUTSIDE_JOB_REQUEST=str(path)), capture_output=True,
            timeout=WMI_TIMEOUT_S, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError(result.stderr.decode("utf-8", "replace").strip()[-300:] or "WMI failed")
    return int(result.stdout.decode("ascii", "replace").strip().splitlines()[-1])
