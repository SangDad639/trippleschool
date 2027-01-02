"""The real Shopee search and the real phone check, without the Triple School sign-in.

Development only, not part of the sold program. The Shopee account and its Chrome window are real,
and a successful search makes a real short link. Accounts sign in in this program's own Chrome
profiles, and Facebook and Meta AI can also use the sign-ins "Shopee to Facebook Ads" and "Auto Motion Post"
already hold on this computer, the same as in the sold program. Phones are found over the real USB and adb. Nothing is generated or posted, and nothing is shown as ready until it has been checked.
    python dev.py
"""
import argparse
import os

import capabilities
import page_key
import shared_logins
from providers import Provider
from simulate import LocalAccount
from start import APP, REOPENED, build_server, serve, show_running, start_workers
from storage import FolderInUse

PORT = 8877


class DevAccount(LocalAccount):
    def public(self):
        return dict(super().public(), email="โหมดพัฒนา · บัญชีจริง · โพสต์จริงเมื่อกด")


class DevProvider(Provider):
    MODE = "development"

    def capabilities(self):
        return capabilities.development()

    def incident(self, task, kind):
        pass        # a development run must not ask Codex to change the code by itself


def seed(engine):
    """Offer the sign-ins this computer really has straight away. Nothing else is made up."""
    shared_logins.add_to(engine, shared_logins.discover())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--ui-only", action="store_true", help="Inspect the saved queue without workers")
    parser.add_argument("--data", default=str(APP / "dev-data"))
    args = parser.parse_args()
    kept = page_key.read(args.data) if os.environ.pop(REOPENED, None) == "1" else ""
    try:
        server = build_server(args.port, args.data, account_factory=DevAccount, provider_factory=DevProvider,
                              key_maker=lambda root: kept or page_key.make(root))
    except FolderInUse:
        return show_running(args.port, not args.no_browser, page_key.read(args.data))
    server.ui_only = args.ui_only
    if not args.ui_only:
        seed(server.engine)
        server.watch_entry = "dev.py"
    start_workers(server)
    serve(server, not args.no_browser and not kept)


if __name__ == "__main__":
    main()
