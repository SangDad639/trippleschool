"""Open this package, never silently reuse a different running package."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser

import outside_job

PORT = 8863
URL = f"http://127.0.0.1:{PORT}"
LEGACY = {
    "62904bc5d849f28711523998b6564f4092ac71600113a9992df95b73c5a0e34f": "0.3.7",
    "85c3edff857c638304b0235b742af7515461a40d3d95c00a6e8b4eb35a4e31f3": "0.3.7",

    "1bfe82e68eb0d4700f24394534003410d7460841c7ce097d15a11bae20d0d91f": "0.3.6",
    "25fc645567d4ce6333353e8517344a3321d4705620e8e54f3cf20cb8c7d43602": "0.3.7",
}


def data_root():
    """engine.py's folder, found without loading the program."""
    if os.getenv("VDO_ENG_DATA_DIR"):
        return Path(os.environ["VDO_ENG_DATA_DIR"])
    if sys.platform == "darwin":
        import mac_env
        return mac_env.DATA_ROOT
    return Path(os.getenv("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_info(root):
    """Include backend code as well as frontend; capture once at server startup."""
    files = sorted(p for p in root.iterdir() if p.is_file() and
                   (p.suffix in (".py", ".js", ".css", ".html") or p.name == "VERSION"))
    manifest = [(p.name, digest(p.read_bytes())) for p in files]
    return {"product": "Auto Motion Post", "version": (root / "VERSION").read_text().strip(),
            "build": digest(json.dumps(manifest).encode()),
            "app": digest((root / "app.js").read_bytes())}


def page_open():
    """True when a page of the running app is open (start.py /page); a build without it says no."""
    try:
        return json.loads(get_bytes("/page")).get("open") is True
    except (OSError, ValueError, AttributeError):
        return False


def get_bytes(path):
    # Local requests must not go through a configured web proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(URL + path, timeout=5) as response:
        return response.read()


def powershell(script):
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            capture_output=True, encoding="utf-8", timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("ตรวจบริการเดิมไม่สำเร็จ จึงยังไม่หยุดโปรแกรม")
    return json.loads(result.stdout.lstrip("\ufeff"))


def listener():
    if sys.platform == "darwin":
        import mac_guard
        return mac_guard.listener(PORT)
    return powershell(r'''
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
$rows=@(Get-NetTCPConnection -State Listen -LocalPort 8863 -ErrorAction SilentlyContinue)
$owners=@($rows.OwningProcess | Select-Object -Unique)
if($owners.Count -eq 0){'null';exit}
if($owners.Count -ne 1){throw 'Ambiguous port owner'}
$p=Get-CimInstance Win32_Process -Filter ("ProcessId="+$owners[0])
if(-not $p){throw 'Missing process'}
[pscustomobject]@{pid=$p.ProcessId;parent=$p.ParentProcessId;name=$p.Name;command=$p.CommandLine;
 created=$p.CreationDate.ToUniversalTime().ToString('o');
 children=@(Get-CimInstance Win32_Process -Filter ("ParentProcessId="+$p.ProcessId)).Count}|ConvertTo-Json -Compress
''')


def trusted_process(process):
    if sys.platform == "darwin":
        return re.fullmatch(r"python[0-9.]*", process["name"], re.I) is not None and runs_the_app(process["args"])
    if process["name"].lower() not in ("python.exe", "pythonw.exe"):
        return False
    # Parse Windows quoting instead of matching script names inside -c strings.
    import ctypes
    from ctypes import wintypes
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    count = ctypes.c_int()
    pointer = shell.CommandLineToArgvW(process.get("command") or "", ctypes.byref(count))
    if not pointer:
        return False
    try:
        args = [pointer[i] for i in range(count.value)]
    finally:
        kernel.LocalFree(pointer)
    return runs_the_app(args)


def runs_the_app(args):
    """True when the arguments after python's own options are this app's script, not text that names it."""
    index = 1
    while index < len(args):
        if args[index] in ("-B", "-u", "-E", "-I", "-s"):
            index += 1
        elif args[index:index + 2] == ["-X", "utf8"]:
            index += 2
        else:
            break
    return (index < len(args) and Path(args[index]).name.lower() in ("start.py", "launch.py") and
            all(arg in ("--open", "--require-current") for arg in args[index + 1:]))


def busy(channel):
    if not isinstance(channel, dict) or "active" not in channel or "tasks" not in channel:
        raise ValueError("อ่านสถานะช่องไม่ได้ จึงยังไม่หยุดโปรแกรม")
    if channel["active"]:
        return True
    lab = channel.get("pilotLab") or {}
    if lab.get("editor") or any(t.get("editor") for t in lab.get("items", [])):
        return True
    tasks = list(channel["tasks"])
    if channel.get("pilot"):
        tasks.append(channel["pilot"])
    for task in tasks:
        issue = task.get("postIssue") or {}
        if not isinstance(issue, dict):
            raise ValueError("อ่านสถานะโพสต์ไม่ได้ จึงยังไม่หยุดโปรแกรม")
        if (task.get("editor") or task.get("state") in ("making", "sending", "pending") or
                task.get("preview") in ("working", "pending") or
                (task.get("voiceRetry") and not task.get("awaitingRepair")) or
                task.get("repairContinuation") or issue.get("editor")):
            return True
    return False


def assert_idle(data_root):
    # Check both live state and durable state, including paused channels.
    live = json.loads(get_bytes("/state"))
    if not isinstance(live, list) or any(busy(c) for c in live):
        raise RuntimeError("ยังมีงานกำลังทำอยู่ รอสร้างเสียง ผลิตคลิป หรือโพสต์ให้เสร็จ แล้วเปิดโปรแกรมใหม่อีกครั้ง")
    saved = []
    for path in data_root.glob("*/state.json"):
        channel = json.loads(path.read_text(encoding="utf-8-sig"))
        # Deleted channels are not loaded or scheduled by engine.load().
        if channel.get("deletedAt"):
            continue
        if busy(channel):
            raise RuntimeError("ยังมีงานค้างอยู่ จึงยังไม่สลับบริการโปรแกรม")
        saved.append(channel["id"])
    if sorted(saved) != sorted(c["id"] for c in live):
        raise RuntimeError("บริการเดิมใช้ข้อมูลคนละโฟลเดอร์ จึงยังไม่หยุดโปรแกรม")


def stop_verified(process):
    # Pin creation time and command line to prevent stopping a reused PID.
    if sys.platform == "darwin":
        import mac_guard
        return mac_guard.stop(process, PORT)
    token = json.dumps(process, ensure_ascii=True).encode().hex()
    powershell(r'''
$ErrorActionPreference='Stop'
$hex='TOKEN'
$bytes=New-Object byte[] ($hex.Length/2)
for($i=0;$i -lt $bytes.Length;$i++){$bytes[$i]=[Convert]::ToByte($hex.Substring($i*2,2),16)}
$expected=[Text.Encoding]::UTF8.GetString($bytes)|ConvertFrom-Json
$p=Get-CimInstance Win32_Process -Filter ("ProcessId="+$expected.pid)
$owners=@(Get-NetTCPConnection -LocalPort 8863 -State Listen -ErrorAction Stop|Select-Object -ExpandProperty OwningProcess -Unique)
if(-not $p -or $owners.Count -ne 1 -or $owners[0] -ne $p.ProcessId -or
 $p.CreationDate.ToUniversalTime().ToString('o') -cne $expected.created -or
 $p.CommandLine -cne $expected.command -or
 @(Get-CimInstance Win32_Process -Filter ("ParentProcessId="+$p.ProcessId)).Count){throw 'Service changed or busy'}
Stop-Process -Id $p.ProcessId -ErrorAction Stop
'true'
'''.replace("TOKEN", token))


def open_page(url):
    """The customer's usual browser. On a Mac that is their Chrome, which the app needs there anyway."""
    if sys.platform == "darwin":
        import mac_env
        if mac_env.open_in_chrome(url):
            return
    webbrowser.open(url)


def prepare(root, data_root, *, open_browser=True):
    process = listener()
    if not process:
        return False
    if not trusted_process(process):
        raise RuntimeError("พอร์ต 8863 ถูกใช้งานโดยโปรแกรมอื่น จึงยังไม่หยุดโปรแกรมนั้น")
    expected = build_info(root)
    actual_app = digest(get_bytes("/app.js"))
    try:
        actual = json.loads(get_bytes("/build-info"))
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        actual = None
    if actual is not None:
        if (not isinstance(actual, dict) or actual.get("product") != expected["product"] or
                actual.get("app") != actual_app):
            raise RuntimeError("ยืนยันตัวโปรแกรมที่กำลังทำงานไม่ได้")
        if actual.get("build") == expected["build"]:
            if open_browser and not page_open():
                open_page(URL + "/?build=" + expected["build"])
            return True
        old_version = actual["version"]
    else:
        old_version = LEGACY.get(actual_app)
        if old_version is None:
            raise RuntimeError("พบโปรแกรมชุดอื่นที่ยังยืนยันไม่ได้ จึงยังไม่หยุดบริการ")
    def version(value):
        if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise ValueError("อ่านรุ่นโปรแกรมไม่ได้")
        return tuple(map(int, value.split(".")))
    if version(old_version) > version(expected["version"]):
        raise RuntimeError("มีโปรแกรมรุ่นใหม่กว่าทำงานอยู่ กรุณาเปิดจากโฟลเดอร์รุ่นใหม่")
    if process["children"]:
        raise RuntimeError("โปรแกรมเดิมมีงานกำลังทำอยู่ จึงยังไม่สลับบริการ")
    assert_idle(data_root)
    # Recheck immediately before handing over; do not restart a changed process.
    current = listener()
    if current != process:
        raise RuntimeError("สถานะโปรแกรมเปลี่ยน กรุณาเปิดใหม่อีกครั้ง")
    assert_idle(data_root)
    stop_verified(process)
    for _ in range(100):
        if listener() is None:
            return False
        time.sleep(0.1)
    raise RuntimeError("บริการเดิมยังไม่ปิด จึงยังไม่เปิดบริการซ้ำ")


@contextmanager
def launch_lock():
    path = Path(tempfile.gettempdir()) / "AutoMotionPost-8863-launch.lock"
    if sys.platform == "darwin":
        import fcntl
        with path.open("a+b") as stream:  # closing the file lets go of the lock
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("กำลังเปิดโปรแกรมอยู่ กรุณารอสักครู่") from exc
            yield
        return
    import msvcrt
    with path.open("a+b") as stream:
        stream.seek(0, 2)
        if not stream.tell():
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("กำลังเปิดโปรแกรมอยู่ กรุณารอสักครู่") from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def start_outside_job(root, args):
    """Run the server on its own, so closing whatever started it (an AI app, a console) cannot stop it."""
    windowless = Path(sys.executable).with_name("pythonw.exe")
    if windowless.is_file():
        args = [str(windowless), *args[1:]]
    log = root / "build" / "server.log"
    log.parent.mkdir(exist_ok=True)
    log.write_bytes(b"")
    pid = outside_job.start(args, cwd=root, log=log)
    # A Mac checks every new library the first time it loads, which can take minutes. A server that
    # ended there is noticed at once.
    mac = sys.platform == "darwin"
    for _ in range(360 if mac else 60):
        current = listener()
        if current and trusted_process(current):
            return 0
        if mac:
            import mac_guard
            if mac_guard.ended(pid):
                break
        time.sleep(0.5)
    raise RuntimeError("เปิดโปรแกรมยังไม่สำเร็จ ดูรายละเอียดใน build/server.log")


def main(*, open_browser=True):
    root = Path(__file__).resolve().parent
    try:
        with launch_lock():
            if prepare(root, data_root(), open_browser=open_browser):
                return 0
            # A concurrent old launcher must never make this process reuse its UI.
            args = [sys.executable, "-X", "utf8", str(root / "start.py"), "--require-current"]
            if open_browser:
                args.append("--open")
            if os.name == "nt" or sys.platform == "darwin":
                return start_outside_job(root, args)
            child = subprocess.Popen(args, cwd=root)
            # Release the launch lock only after startup owns the port.
            for _ in range(60):
                if child.poll() is not None:
                    return child.returncode
                current = listener()
                # A Windows venv redirector starts the actual interpreter as a child.
                if (current and (current["pid"] == child.pid or current.get("parent") == child.pid)
                        and trusted_process(current)):
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("เปิดโปรแกรมยังไม่สำเร็จ กรุณาตรวจหน้าต่างโปรแกรม")
        return child.wait()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Auto Motion Post: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
