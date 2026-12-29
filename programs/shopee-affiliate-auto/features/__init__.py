"""Feature modules plug their HTTP commands in here, so start.py never grows a branch per feature.

Each module in ``MODULES`` may define:
  ACTIONS  {name: fn(server, payload) -> dict}         POST /api/action {"action": name, ...}
  GETS     {path: fn(handler, query) -> None}          GET path, after the Host and sign-in checks
  STREAMS  {path: fn(handler) -> None}                 POST path with a raw body (uploads), after the
                                                       Host, token and sign-in checks
  REFUSALS {name: fn(caps, payload, state) -> str}     why an ACTION must not run in this build ("" = may)

A handler raises ValueError with a Thai message for a request that cannot be done. Slow work (a
phone, Chrome, an AI) is started in the background and read back from /api/state; a handler never
calls a device or a browser while holding ``engine.lock``.
"""
import importlib

MODULES = ("accounts", "products", "media", "queue", "clips", "clip10", "issues", "templates", "setup", "posts", "library")


def load():
    actions, gets, streams, refusals = {}, {}, {}, {}
    for name in MODULES:
        module = importlib.import_module("features." + name)
        for table, found in ((actions, "ACTIONS"), (gets, "GETS"), (streams, "STREAMS"), (refusals, "REFUSALS")):
            for key, fn in getattr(module, found, {}).items():
                if key in table:
                    raise RuntimeError(f"{key} is claimed twice ({name})")
                table[key] = fn
    return dict(actions=actions, gets=gets, streams=streams, refusals=refusals)


def public(server, state):
    """Extra keys for /api/state, from each module's optional ``public(server, state) -> dict``."""
    extra = {}
    for name in MODULES:
        fn = getattr(importlib.import_module("features." + name), "public", None)
        if fn:
            extra.update(fn(server, state))
    return extra
