"""Phase 3: account checks for Shopee, Meta AI, Facebook and YouTube in this program's own Chrome
profiles. See features/__init__.py for the contract.

  accountRecheck {id}   look again in the background, without opening a window for the person
  reloadPages    {id}   the same for Facebook Pages and YouTube channels (taken over from start.py,
                        which would open a sign-in window to reload a list)

Both start the check on its own thread and answer at once; the card reads the result from
/api/state. The bookkeeping mirrors start.Handler.connect, so deleting the account cancels it.
"""
import inspect
import threading

import account_checks
import shopee_limits
import capabilities

_LISTS = ("fb", "yt")


def _find(server, account_id):
    account = next((a for a in server.engine.snapshot()["accounts"] if a["id"] == account_id), None)
    if not account:
        raise ValueError("ไม่พบบัญชี")
    return account


def _run(provider, account, progress, cancel):
    """A connector that cannot look in the background (simulation) is simply asked to connect."""
    if "recheck" in inspect.signature(provider.connect).parameters:
        return provider.connect(account, progress, cancel, recheck=True)
    return provider.connect(account, progress, cancel)


def _start(server, account):
    engine, key = server.engine, account["id"]
    cancellation = threading.Event()
    with engine.lock:
        if key in engine.busy:
            raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
        server.login_cancel[key] = cancellation
        server.login_status[key] = "checking"
        engine.busy.add(key)

    def progress(status):
        with engine.lock:
            if not cancellation.is_set():
                server.login_status[key] = status

    def work():
        try:
            _run(engine.provider, account, progress, cancellation)
        finally:
            with engine.lock:
                server.login_status.pop(key, None)
                server.login_cancel.pop(key, None)
                engine.busy.discard(key)

    threading.Thread(target=work, daemon=True).start()
    return {"ok": True}


def _recheck(server, payload):
    if server.ui_only:
        raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า คิวงานยังไม่เริ่มทำงาน")
    account = _find(server, payload.get("id"))
    if payload.get("action") == "reloadPages" and account["service"] not in _LISTS:
        raise ValueError("เลือกบัญชี Facebook หรือ YouTube ที่ต้องการโหลดรายชื่อ")
    refused = (account_checks.refusal(server.engine.provider, account)
               or shopee_limits.blocker(server.engine.provider, account, recheck=True))
    if refused:
        raise ValueError(refused)
    return _start(server, account)


def _refuse(caps, payload, state):
    """The same rule as a sign-in: a service this build cannot connect is not checked either."""
    return capabilities.refusal(caps, dict(payload, action="connect"), state)


ACTIONS = {"accountRecheck": _recheck, "reloadPages": _recheck}
GETS = {}
STREAMS = {}
REFUSALS = {"accountRecheck": _refuse}
