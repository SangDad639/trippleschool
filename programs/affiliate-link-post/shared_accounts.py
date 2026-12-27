"""Discover connection metadata and reuse managed service profiles on this machine."""
import hashlib
import json
import os
from pathlib import Path
import re
from facebook_pages import normalize_pages

APP=Path(__file__).resolve().parent
def read(path):
    try:
        value=json.loads(Path(path).read_text("utf-8-sig"))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}

def discover(shopee=None,auto=None,*,data_root=None):
    if shopee is None:
        name="shopee-to-facebook-ads-affiliate"
        # An updated executable may live elsewhere while still using an existing installation's data.
        sibling=Path(data_root).resolve().parent.parent/name if data_root is not None else None
        shopee=sibling if sibling is not None and sibling.is_dir() else APP.parent/name
    shopee=Path(shopee)
    pointer=shopee/"data-root.local.txt"
    if pointer.exists():
        configured=Path(pointer.read_text("utf-8-sig").strip())
        if configured.is_absolute():shopee=configured
    root=shopee/"profiles"
    cache=read(root/"connections-state.json")
    rows={}
    def add(service,profile,metadata,source,connected=False):
        profile=Path(profile).resolve()
        if not (profile/"Default").is_dir():return
        key=service+":"+os.path.normcase(str(profile))
        existing=rows.get(key,{})
        pages={str(p["id"]):p for p in existing.get("pages",[])}
        for p in normalize_pages(metadata.get("pages",[]),str(metadata.get("owner",""))):
            pages[p["id"]]=p
        name=metadata.get("person") or existing.get("name") or ("Facebook" if service=="fb" else "Meta AI")+" จาก "+source
        rows[key]=dict(id=hashlib.sha256(key.encode()).hexdigest()[:32],service=service,
            name=name,sharedProfile=str(profile),source=source,connected=connected or existing.get("connected",False),
            pages=list(pages.values()),owner=metadata.get("owner") or existing.get("owner",""),error="")
    profile=root/("ads" if (root/"ads"/"Default").is_dir() else "persist-meta_ai-studio")
    ads=cache.get("ads",{})
    if not ads.get("disabled"):add("fb",profile,ads,"Shopee to Facebook Ads",ads.get("connected") is True)
    meta=cache.get("meta",{})
    if not meta.get("disabled"):add("ai",root/"persist-meta_ai-studio",meta,"Shopee to Facebook Ads",meta.get("connected") is True)
    auto=Path(auto or os.environ.get("VDO_ENG_DATA_DIR") or Path.home()/"AppData"/"Local"/"TripleSchool"/"VdoEngPost")
    cached=read(auto/"facebook-pages-cache.json")
    if cached.get("profile"):
        candidate=Path(cached["profile"]).resolve()
        if candidate==profile.resolve():add("fb",candidate,cached.get("account",{}),"Auto Motion Post",True)
    paths=list((auto/"facebook-accounts").glob("*/account.json"))+list(auto.glob("*/account.json"))
    for path in paths:
        if re.fullmatch("[a-f0-9]{32}",path.parent.name):
            add("fb",path.parent/"facebook-chrome",read(path),"Auto Motion Post",True)
    return list(rows.values())

def import_connections(engine):
    found=discover(data_root=engine.root)
    count=0
    with engine.lock:
        state=engine.get("state")
        removed={a["id"] for a in state.get("removedAccounts",[])}
        for account in found:
            if account["id"] in removed:continue
            existing=next((a for a in state["accounts"] if a["id"]==account["id"]),None)
            if existing is None:
                state["accounts"].append(account)
                count+=1
            else:
                # A local login check is newer evidence than the source cache.
                keep={"connected","error"}
                if existing.get("pagesCheckedAt"):keep.update({"pages","owner","name"})
                existing.update({k:v for k,v in account.items() if k not in keep})
        engine.commit(state)
    return {"ok":True,"added":count}
