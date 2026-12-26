"""Run MV Studio's original feedback CLI with this program's account and data (the program must be open).

    python feedback_cli.py [--port 8877] [--data <folder>] watch | show | reply | report | ack

--port 8875 is the program itself (data/); 8877 is a development run, dev.py (dev-data/). See AGENTS.md.
"""
import argparse
from pathlib import Path
import sys

import httpx

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / ".deps"))

from feedback_service import load_original  # noqa: E402
import page_key  # noqa: E402

PORT, DEV_PORT = 8875, 8877
WAIT = 540      # under a typical 10-minute command timeout
CLOSED = "เปิดโปรแกรม Shopee Affiliate Auto ก่อน"
SIGNED_OUT = "เข้าสู่ระบบ Shopee Affiliate Auto ก่อน"
CHANGED = "บัญชีเปลี่ยนไป กรุณาเริ่มรับข้อความอีกครั้ง"


def where(argv):
    """-> (port, data folder, the arguments left for the original CLI)."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--data")
    args, rest = parser.parse_known_args(argv)
    return args.port, Path(args.data or APP / ("dev-data" if args.port == DEV_PORT else "data")), rest


def watch(original, wait):
    """A dedicated process: the original watcher's imports are bound to the same account and storage."""
    chat = original.current()
    if not chat:
        sys.exit(SIGNED_OUT)
    chat.folder.mkdir(parents=True, exist_ok=True)
    sys.modules.update(feedback=original, statusio=original.statusio)
    from feedback_original import watch as watcher
    watcher.PROJECTS = chat.folder
    watcher.next_job(wait)


def main(argv=None):
    port, root, rest = where(sys.argv[1:] if argv is None else argv)
    # Reads the running program's session. Never refreshes or overwrites its credentials.
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5) as client:
        def account():
            try:
                state = client.get("/api/account", headers={page_key.HEADER: page_key.read(root)}).raise_for_status().json()
            except (httpx.HTTPError, ValueError):
                sys.exit(CLOSED)
            return state.get("feedbackAs") if state.get("loggedIn") else None

        active = account()
        if not active:
            sys.exit(SIGNED_OUT)

        def identity():
            if account() != active:
                sys.exit(CHANGED)
            return active

        original = load_original(root, identity)
        if rest[:1] == ["watch"]:
            parser = argparse.ArgumentParser(prog="feedback_cli.py watch")
            parser.add_argument("--wait", type=int, default=WAIT)
            return watch(original, parser.parse_args(rest[1:]).wait)
        sys.argv = [sys.argv[0], *rest]     # the original CLI reads sys.argv itself
        return original.main()


if __name__ == "__main__":
    main()
