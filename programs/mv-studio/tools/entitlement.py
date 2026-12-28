"""Who may use MV Studio. It is paid only: the Triple School server decides, this app never decides by itself.

States (evaluate()["state"]):
  signed_out     nobody is logged in, or the server ended the session (expired, or used on another machine)
  unreachable    the server cannot be asked, so nothing new may start (the saved login is kept)
  not_entitled   logged in without a purchase or an active yearly membership
  slip_pending   ... with a payment slip waiting for review
  slip_rejected  ... with the last slip rejected
  needs_install  entitled, but the full pack is missing or incomplete
  ready          entitled and installed

require() asks the server again every time: call it before anything that starts, resumes, edits, creates media,
assembles or exports. Reading finished files needs only a login. Polling for results already paid for needs nothing.

  py tools/entitlement.py check      first line READY, or BLOCKED <state>: <message>; exit code 0 only when ready
"""
import base64
import json
import sys
import threading
import time

import cloud
import reviews

RENEW_BEFORE_S = 6 * 86400  # a session lasts 7 days: renew it once it is more than a day old
RETRY_DELAY_S = 1.0         # one quiet retry before calling the server unreachable
UNREACHABLE_REUSE_S = 10    # page polls do not repeat a failed network call more often than this
SWITCH_TRIES = 3            # asks again when the account changed while the server was answering
WAITABLE = frozenset({"signed_out", "needs_install", "unreachable"})  # solved in the page while the AI keeps waiting

MESSAGES = {
    "signed_out": "เข้าสู่ระบบ Triple School ในหน้า MV Studio ก่อน",
    "unreachable": "ตรวจสอบสิทธิ์กับ Triple School ไม่ได้ จึงยังเริ่มงานใหม่ไม่ได้ · ตรวจอินเทอร์เน็ตแล้วลองใหม่",
    "not_entitled": "บัญชีนี้ยังไม่มีสิทธิ์ใช้ MV Studio · ซื้อหรือสมัครสมาชิกรายปีที่ triple-school.com แล้วกดตรวจสิทธิ์",
    "slip_pending": "กำลังรอตรวจสลิป ไม่ต้องจ่ายซ้ำ · ดูสถานะที่หน้าเว็บแล้วกดตรวจสิทธิ์อีกครั้ง",
    "slip_rejected": "สลิปไม่ผ่านการตรวจ · ส่งสลิปใหม่ที่หน้าเว็บ Triple School",
    "needs_install": "โปรแกรมยังติดตั้งไม่ครบ · เปิดหน้า MV Studio เพื่อติดตั้งหรือซ่อม",
    "ready": "พร้อมใช้งาน",
}


class Denied(reviews.Blocked):
    """A refusal. A kind of reviews.Blocked, so every caller that handles a blocked step handles this too."""

    def __init__(self, state, message):
        super().__init__(message)
        self.state = state


def cli_text(error):
    """How the command line tools print an error: refusals start with BLOCKED <state>, which the skills look for."""
    return f"BLOCKED {error.state}: {error}" if isinstance(error, Denied) else str(error)


_cache = {}  # token -> (monotonic time, server answer)
_lock = threading.Lock()


def forget():
    with _lock:
        _cache.clear()


def _result(state, email="", message=""):
    return {"state": state, "email": email, "message": message or MESSAGES[state]}


def _expires_soon(token):
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"]) - time.time() < RENEW_BEFORE_S
    except (IndexError, KeyError, TypeError, ValueError):
        return False


def _ask(method, path, token, attempts=2):
    for left in reversed(range(attempts)):
        try:
            return cloud.request(method, path, {} if method == "POST" else None, token)
        except cloud.CloudError as e:
            if not left or not (e.code == "OFFLINE" or e.status >= 500):
                raise
            time.sleep(RETRY_DELAY_S)


def _purchase_state(token):
    """Why a logged-in account is not entitled: the slip status the sales page shows, when there is one."""
    try:
        info = cloud.request("GET", "/product", token=token)
    except cloud.CloudError:
        return "not_entitled", ""
    enrollment = info.get("enrollment") or {}
    if enrollment.get("status") == "pending":
        return "slip_pending", ""
    if enrollment.get("status") == "rejected":
        reason = str(enrollment.get("rejection_reason") or "").strip()
        return "slip_rejected", MESSAGES["slip_rejected"] + (f" · เหตุผล: {reason}" if reason else "")
    return "not_entitled", ""


def _server_answer(account):
    """What the server says now: state "entitled" (pack not checked yet), or one of the refusing states."""
    token, email = account["token"], account.get("email", "")
    try:
        user = _ask("GET", "/auth/me", token)["user"]
        edition, email = user.get("edition", "free"), user.get("email") or email
    except cloud.CloudError as e:
        if e.status == 401:  # expired, or the account is in use on another machine
            cloud.forget_account(token)
            return _result("signed_out", message=str(e))
        return _result("unreachable", email)
    except (AttributeError, KeyError, TypeError):
        return _result("unreachable", email)
    cloud.note_edition(token, edition)
    if _expires_soon(token):
        cloud.refresh()
    if edition != "full":
        state, message = _purchase_state(token)
        return _result(state, email, message)
    return {"state": "entitled", "email": email, "message": ""}


def evaluate(max_age=0.0):
    """{"state", "email", "message"}. max_age > 0 lets a page poll reuse a recent answer."""
    for _ in range(SWITCH_TRIES):
        account = cloud.load_account()
        result = _evaluate(account, max_age)
        now = cloud.load_account()
        if (now or {}).get("email") == (account or {}).get("email") or (not now and result["state"] == "signed_out"):
            return result
    return _result("unreachable")


def _evaluate(account, max_age):
    if not account:
        return _result("signed_out")
    token = account["token"]
    with _lock:
        hit = _cache.get(token)
    limit = min(max_age, UNREACHABLE_REUSE_S) if hit and hit[1]["state"] == "unreachable" else max_age
    if hit and limit and time.monotonic() - hit[0] <= limit:
        answer = hit[1]
    else:
        answer = _server_answer(account)
        if answer["state"] != "signed_out":
            with _lock:
                _cache[token] = (time.monotonic(), answer)
    if answer["state"] != "entitled":
        return answer
    installed = not cloud.pack_problem() and cloud.install_finished()
    return _result("ready" if installed else "needs_install", answer["email"])


def require(action=""):
    """Ask the server now and raise Denied unless this account may do new work."""
    result = evaluate()
    if result["state"] != "ready":
        raise Denied(result["state"], result["message"])
    return result


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] != ["check"]:
        print(__doc__)
        return 2
    result = evaluate()
    if result["state"] == "ready":
        print("READY")
        return 0
    print(cli_text(Denied(result["state"], result["message"])))
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Thai messages must not crash a cp874 console
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
