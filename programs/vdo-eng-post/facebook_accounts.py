"""Local Facebook account inventory. Chrome keeps each account's session."""
import asyncio
import re

from core import read, write

ACCOUNT_ID = r"(?:local|channel):[a-f0-9]{32}"
locks: dict[str, asyncio.Lock] = {}


def lock(account, channel):
    return locks.setdefault(account or f"channel:{channel}", asyncio.Lock())


def folder(root, account, channel):
    if account in ("", "existing"):
        return root / channel
    if not re.fullmatch(ACCOUNT_ID, account):
        raise ValueError("บัญชี Facebook ไม่ถูกต้อง")
    source, identifier = account.split(":")
    return (root / "facebook-accounts" if source == "local" else root) / identifier


def inventory(root, channels, existing):
    rows = {}
    if existing:
        rows["existing"] = {**existing, "id": "existing", "person": "บัญชี Facebook ที่เชื่อมไว้"}
    for path in sorted((root / "facebook-accounts").glob("*/account.json")):
        if re.fullmatch(r"[a-f0-9]{32}", path.parent.name):
            account = f"local:{path.parent.name}"
            rows[account] = {**read(path), "id": account}
    for channel in channels.values():
        account = f"channel:{channel['id']}"
        saved = root / channel["id"] / "account.json"
        if saved.exists():
            rows[account] = {**read(saved), "id": account}
            continue
        config = channel["config"]
        person = channel.get("person") or config.get("facebook_person")
        if person and not channel.get("shared", config.get("shared")) and not config.get("facebook_account"):
            if (root / channel["id"] / "facebook-chrome/Default").is_dir():
                rows[account] = {"id": account, "person": person, "pages": channel.get("pages", [])}
    return rows


def remember(path, result):
    record = {k: result[k] for k in ("person", "pages", "owner")}
    if result.get("warning"):
        previous = read(path / "account.json") if (path / "account.json").exists() else {}
        if previous.get("owner") == result["owner"] and previous.get("pages"):
            if {p["id"] for p in previous["pages"]} - {p["id"] for p in result["pages"]}:
                raise ValueError("โหลดเพจไม่ครบ เก็บรายชื่อเดิมไว้ กดโหลดเพจใหม่อีกครั้ง")
        record["warning"] = result["warning"]
    write(path / "account.json", record)
