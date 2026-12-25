"""The real Shopee search and the real phone check, without the Triple School sign-in.

Development only, not part of the sold program. The Shopee account and its Chrome window are real,
and a successful search makes a real short link. Accounts sign in in this program's own Chrome
profiles, and Facebook and Meta AI can also be checked through the sign-ins "Shopee to Facebook Ads"
already holds on this computer. Phones are found over the real USB and adb. Nothing is generated or posted, and nothing is shown as ready until it has been checked.
    python dev.py
"""
import argparse

import capabilities
import shared_logins
from providers import Provider
from simulate import LocalAccount
from start import APP, build_server, serve, show_running, start_workers
from storage import FolderInUse

PORT = 8877


class DevAccount(LocalAccount):
    def public(self):
        return dict(super().public(), email="โหมดพัฒนา · บัญชีจริง · โพสต์จริงเมื่อกด")


class DevProvider(Provider):
    MODE = "development"

    def capabilities(self):
        return capabilities.development()

    def connect_refusal(self, account):
        """Here an account may also use the sign-in "Shopee to Facebook Ads" holds (shared_logins.py)."""
        return ""

    def connect(self, account, progress, cancel=None, *, recheck=False):
        # Accounts in this program's own profiles and shared ones are checked the same way
        # (account_checks.py); what this build cannot connect is refused there with its reason.
        return super().connect(account, progress, cancel, recheck=recheck)

    def incident(self, task, kind):
        pass        # a development run must not ask Codex to change the code by itself


def seed(engine):
    """Offer the sign-ins this computer really has. Nothing else is made up."""
    shared_logins.add_to(engine, shared_logins.discover())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data", default=str(APP / "dev-data"))
    args = parser.parse_args()
    try:
        server = build_server(args.port, args.data, account_factory=DevAccount, provider_factory=DevProvider)
    except FolderInUse:
        return show_running(args.port, not args.no_browser)
    seed(server.engine)
    start_workers(server)
    serve(server, not args.no_browser)


if __name__ == "__main__":
    main()
