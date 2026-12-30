"""Who may use the program's page.

The page is served on this computer only, but every Windows user and every program here can reach that address. So the
program opens its page with a key kept in the data folder; the browser then holds it in a cookie no page script can
read and no other site can send. Whoever types the bare address gets the empty page and a line saying how to open it.

Every start makes a new key, so one that leaked is worth nothing after the next. Only the copy that holds the data folder
(storage.lock_folder) makes one; everybody else reads it.
"""
import hmac
from pathlib import Path
import secrets

FILE = "page.key"
PORT_FILE = "page.port"         # where the copy that made the key answers: not always the usual port
HEADER = "X-App-Key"            # for our own command line helper (feedback_cli.py)
KEEP_SECONDS = 400 * 24 * 3600  # the longest a browser keeps one: an open page goes on working after a restart
_SHORTEST = 32
WHERE_TO_OPEN = "เปิดหน้านี้จากไอคอน เปิด Shopee Affiliate Auto บนเดสก์ท็อป"


def read(root):
    """The key the running program uses, or "" before it made one."""
    try:
        key = (Path(root) / FILE).read_text("ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return key if len(key) >= _SHORTEST else ""


def make(root):
    """A new key, for the copy that just took this data folder."""
    key = secrets.token_urlsafe(32)
    Path(root).mkdir(parents=True, exist_ok=True)
    (Path(root) / FILE).write_text(key, "ascii")
    return key


def keep_port(root, port):
    (Path(root) / PORT_FILE).write_text(str(port), "ascii")


def port_of(root, usual):
    """The port the copy of this data folder opened last, or the usual one."""
    try:
        port = int((Path(root) / PORT_FILE).read_text("ascii"))
    except (OSError, ValueError):
        return usual
    return port if 0 < port < 65536 else usual


def _name(port):
    return f"shopee-auto-{port}"        # cookies are shared by all ports of one address


def cookie(key, port):
    return f"{_name(port)}={key}; Path=/; Max-Age={KEEP_SECONDS}; HttpOnly; SameSite=Strict"


def same(given, key):
    return bool(given) and hmac.compare_digest(str(given).encode(), key.encode())


def known(headers, key, port):
    """Does this request come from a page the program opened? With no key set (tests, simulate.py) everybody is."""
    if not key or same(headers.get(HEADER), key):
        return True
    # By hand: SimpleCookie drops all of them when another local program left one it cannot read.
    held = (item.strip().partition("=") for item in (headers.get("Cookie") or "").split(";"))
    return any(name == _name(port) and same(value, key) for name, _, value in held)
