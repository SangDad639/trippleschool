"""Run MV Studio's original feedback CLI with this program's account and data."""
from pathlib import Path
import sys

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / ".deps"))


def watch(original, wait):
    # This is a dedicated CLI process. Bind the original watcher's imports to
    # the same account and storage objects used by the feedback CLI.
    chat = original.current()
    if not chat:
        sys.exit("เข้าสู่ระบบ Thaimart ก่อน")
    chat.folder.mkdir(parents=True, exist_ok=True)
    sys.modules.update(feedback=original, statusio=original.statusio)
    from feedback_original import watch as watcher
    watcher.PROJECTS = chat.folder
    watcher.next_job(wait)


def main(root=APP / "data", port=8874):
    import argparse
    import httpx
    from feedback_service import load_original
    # Read the running app's session. Never refresh or overwrite its credentials.
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5) as client:
        def account():
            try:
                state = client.get("/api/account").raise_for_status().json()
            except (httpx.HTTPError, ValueError):
                sys.exit("เปิดโปรแกรม Thaimart ก่อน")
            return state.get("email") if state.get("loggedIn") else None

        active = account()
        if not active:
            sys.exit("เข้าสู่ระบบ Thaimart ก่อน")

        def identity():
            if account() != active:
                sys.exit("บัญชีเปลี่ยนไป กรุณาเริ่มรับข้อความอีกครั้ง")
            return active

        original = load_original(root, identity)
        if sys.argv[1:2] == ["watch"]:
            parser = argparse.ArgumentParser()
            parser.add_argument("--wait", type=int, default=540)
            watch(original, parser.parse_args(sys.argv[2:]).wait)
        else:
            original.main()


if __name__ == "__main__":
    main()
