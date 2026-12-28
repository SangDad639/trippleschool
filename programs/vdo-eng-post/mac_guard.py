"""The program on the app's port on a Mac. launch_guard.py decides; this file only looks and stops.

psutil gives each program's arguments one by one. `ps` joins them with spaces, and the usual folders on a Mac
have spaces in their names (Application Support).
"""
import socket

import psutil

STOP_WAIT_S = 15  # start.py closes by itself within SHUTDOWN_GRACE_S
# Python's own helper process: it stays from the first rendered clip until the app closes, and does no work.
PYTHON_HELPER = "multiprocessing.resource_tracker"


def _answers(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _listens(process, port):
    try:
        return any(row.status == psutil.CONN_LISTEN and row.laddr and row.laddr.port == port
                   for row in process.net_connections("tcp"))
    except psutil.Error:
        return False  # another user's program, or one that just ended


def _works(child):
    try:
        return PYTHON_HELPER not in " ".join(child.cmdline())
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return True


def listener(port):
    """What listens on the port, or None. Raises when something does and we cannot tell what."""
    if not _answers(port):
        return None
    owners = [process for process in psutil.process_iter() if _listens(process, port)]
    if not owners and not _answers(port):
        return None  # it closed while we looked
    if len(owners) != 1:
        raise RuntimeError(f"พอร์ต {port} ถูกใช้งานโดยโปรแกรมอื่นหรือผู้ใช้อื่นของ Mac เครื่องนี้")
    owner = owners[0]
    try:
        return dict(pid=owner.pid, parent=owner.ppid(), name=owner.name(), args=owner.cmdline(),
                    created=owner.create_time(), children=sum(map(_works, owner.children())))
    except psutil.Error as exc:
        raise RuntimeError("ตรวจบริการเดิมไม่สำเร็จ จึงยังไม่หยุดโปรแกรม") from exc


def stop(expected, port):
    """End exactly the program that was checked: same process, start time and arguments, on the port, idle."""
    if listener(port) != expected or expected["children"]:
        raise RuntimeError("สถานะโปรแกรมเปลี่ยน กรุณาเปิดใหม่อีกครั้ง")
    try:
        process = psutil.Process(expected["pid"])
        if process.create_time() != expected["created"]:
            raise RuntimeError("สถานะโปรแกรมเปลี่ยน กรุณาเปิดใหม่อีกครั้ง")
        process.terminate()
        try:
            process.wait(STOP_WAIT_S)
        except psutil.TimeoutExpired:
            process.kill()
            process.wait(STOP_WAIT_S)
    except psutil.NoSuchProcess:
        pass  # it ended by itself
    except psutil.Error as exc:
        raise RuntimeError("บริการเดิมยังไม่ปิด จึงยังไม่เปิดบริการซ้ำ") from exc


def ended(pid):
    """True once a server we started is gone (a zombie is one whose starter has not looked yet)."""
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True
