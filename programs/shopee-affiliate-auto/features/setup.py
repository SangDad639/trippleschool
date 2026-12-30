"""The setup page and the check before a set starts (readiness.py). See features/__init__.py for the contract.

  GET /api/setup               this computer, the accounts, the destinations, the sets
  GET /api/preflight?row=<id>  one set
  codexLogin                   open Codex's own sign-in window
  codexCheck                   look again; when it is signed in, work that waited for Codex goes on by itself
"""
import threading
import time

import codex_cli
import readiness

KEEP = 20           # seconds an answer about this computer is reused, so a page left open costs nothing
_lock = threading.Lock()


def _computer(server, fresh):
    with _lock:
        kept = getattr(server, "computer_check", None)
        if fresh or not kept or time.monotonic() - kept[0] > KEEP:
            kept = server.computer_check = (time.monotonic(), readiness.computer(server.engine.root))
        return kept[1]


def _state(server):
    import shopee_limits
    import product_reserve
    state = server.engine.snapshot()
    shopee_limits.describe(server.engine.provider, state)
    product_reserve.describe(server.engine, state)
    state["phones"] = server.phones.public(state)
    return state


def setup(handler, query):
    server, state = handler.server, _state(handler.server)
    found = readiness.overview(state, _computer(server, query.get("fresh") == ["1"]))
    return handler.reply(found)


def preflight(handler, query):
    server, state = handler.server, _state(handler.server)
    row = next((r for r in state["rows"] if r["id"] == (query.get("row") or [""])[0]), None)
    if not row:
        return handler.reply({"error": "ไม่พบชุดนี้"}, 404)
    return handler.reply(readiness.flow(state, row, _computer(server, query.get("fresh") == ["1"])))


def login(server, payload):
    codex_cli.open_login()
    return {"ok": True}


def check(server, payload):
    found = codex_cli.status()
    server.computer_check = None
    if found["signedIn"]:
        server.engine.clear_hold("codex")
    return found


ACTIONS = dict(codexLogin=login, codexCheck=check)
GETS = {"/api/setup": setup, "/api/preflight": preflight}
