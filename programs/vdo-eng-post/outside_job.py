"""Start the app's server so it outlives whatever started it.

An AI app (Codex …) runs its commands inside a Windows job that kills everything in it when the AI window
closes or restarts. A server started there died with it, and the page beside the AI could not connect until
someone started the app again (which also opened the customer's browser). Breaking away from the job is not
enough: the venv's python.exe puts the real interpreter in a job of its own, and breaking away leaves only
that one (measured 2026-12-23). So Windows itself starts the server, through WMI: a process WMI creates is
in no job of ours. If WMI cannot, the server starts the old way, as our child.

Never from inside a sandbox (customer 2026-12-25, Codex's Windows sandbox = an AppContainer): the server WMI
starts runs outside it, with the sandbox's own LOCALAPPDATA (a folder that does not exist outside, so the data
folder was gone) and where the AI's browser inside the sandbox cannot reach it (ERR_CONNECTION_TIMED_OUT).
There the server starts as our child, inside the sandbox, like before 0.3.9.

A Mac has no such job: a session of its own is enough for the server to outlive the AI and the Terminal window.
"""
import json
import logging
import os
import subprocess
import sys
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


TOKEN_QUERY = 0x0008
TOKEN_IS_APP_CONTAINER = 29


def in_sandbox(env=None):
    """True inside an AppContainer sandbox (Codex's on Windows): its LOCALAPPDATA lives under Packages\\…\\AC."""
    local = (os.environ if env is None else env).get("LOCALAPPDATA", "").lower()
    if "\\packages\\" in local and "\\ac\\" in local:
        return True
    try:
        import ctypes
        from ctypes import wintypes
        advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                               ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        token = wintypes.HANDLE()
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
            return False
        try:
            value, size = wintypes.DWORD(), wintypes.DWORD()
            ok = advapi.GetTokenInformation(token, TOKEN_IS_APP_CONTAINER, ctypes.byref(value),
                                            ctypes.sizeof(value), ctypes.byref(size))
            return bool(ok and value.value)
        finally:
            kernel.CloseHandle(token)
    except (OSError, AttributeError):
        return False


def start(args, *, cwd, env=None, log=None):
    """Start args hidden and on its own; return its process id. Output goes to log when given."""
    env = dict(os.environ if env is None else env)
    if sys.platform == "darwin":
        return _start_as_child(args, cwd, env, log, start_new_session=True)
    if in_sandbox(env):
        logging.info("Inside a sandbox: starting the server as a child, inside it")
    else:
        try:
            return _start_by_wmi(args, cwd, env, log)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            logging.warning("Starting outside the job failed, starting as a child: %s", exc)
    return _start_as_child(args, cwd, env, log,
                           creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)


def _start_as_child(args, cwd, env, log, **own):
    output = open(log, "ab") if log else subprocess.DEVNULL
    try:
        return subprocess.Popen(
            [str(a) for a in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=output,
            stderr=subprocess.STDOUT if log else subprocess.DEVNULL, close_fds=True, **own).pid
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
