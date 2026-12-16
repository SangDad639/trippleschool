"""One replaceable snapshot per local day, not a running sum of repeated polls."""

import sqlite3
from contextlib import closing
import json
from datetime import timedelta
from core import now, money


def connect(d):
    db = sqlite3.connect(d / "ledger.sqlite3", timeout=5)
    db.execute(
        "CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY,stamp TEXT NOT NULL,data TEXT NOT NULL)"
    )
    return db


def reports(d):
    if not (d / "ledger.sqlite3").exists():
        return []
    with closing(connect(d)) as db:
        return [
            json.loads(v)
            for (v,) in db.execute("SELECT data FROM daily ORDER BY day DESC")
        ]


def save_day(d, report):
    with closing(connect(d)) as db, db:
        db.execute(
            "INSERT INTO daily VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET stamp=excluded.stamp,data=excluded.data WHERE excluded.stamp>=daily.stamp",
            (report["day"], report["stamp"], json.dumps(report, ensure_ascii=False)),
        )


def reconcile(d, plan, snap):
    day = snap["day"]
    prior = {}
    for r in reports(d):
        if r["day"] < day:
            for item in r["items"]:
                prior[item["tag"]] = prior.get(item["tag"], 0) + (item["qty"] or 0)
    snap["prior"] = prior
    lookup = {}
    for p in plan["sets"]:
        tag = p["tag"]
        if tag in snap["sets"]:
            snap["sets"][tag]["initial"] = p["budget"]
        for ad in p["ads"]:
            lookup[ad.get("tag", tag)] = tag
    normalized = []
    seen = {}
    for r in snap["orders"]:
        key = r["tag"]
        if key in lookup:
            signature = (key, r["state"], r["quantity"], r.get("commission"))
            if not r["line"] or (r["line"] in seen and seen[r["line"]] != signature):
                snap["complete"] = False
            seen[r["line"]] = signature
            normalized.append(dict(r, tag=lookup[key], source=key))
        elif any(
            key.startswith(p["tag"]) or p["tag"].startswith(key)
            for p in plan["sets"]
            if key
        ):
            snap["complete"] = False
    snap["orders"] = normalized
    return snap


def summarize(plan, snap, demo):
    items = []
    day = snap["day"]
    for p in plan["sets"]:
        tag = p["tag"]
        row = snap["sets"].get(tag, {})
        lines = {
            r["line"]: r for r in snap["orders"] if r["tag"] == tag and r["day"] == day
        }
        confirmed = [
            r for r in lines.values() if r["state"] in ("approved", "completed")
        ]
        qty = sum(r["quantity"] for r in confirmed)
        pending = sum(
            r["quantity"]
            for r in lines.values()
            if r["state"]
            not in ("approved", "completed", "cancelled", "returned", "rejected")
        )
        fee = (
            None
            if any(r.get("commission") in (None, "") for r in confirmed)
            else round(sum(float(money(r["commission"])) for r in confirmed), 2)
        )
        details = []
        for ad in p["ads"]:
            if ad.get("tag", tag) != tag:
                details.append(
                    dict(
                        kind=ad["kind"],
                        qty=sum(
                            r["quantity"]
                            for r in confirmed
                            if r.get("source") == ad["tag"]
                        ),
                    )
                )
        items.append(
            dict(
                tag=tag,
                name=p["name"],
                qty=qty,
                spent=row.get("spent"),
                fee=fee,
                pending=pending,
                ads=details,
            )
        )
    return dict(day=day, stamp=snap["as_of"], items=items, demo=demo)


def demo_days(d, plan):
    for offset in (2, 1, 0):
        when = now() - timedelta(days=offset)
        items = []
        for i, p in enumerate(plan["sets"]):
            n = max(
                0,
                [4, 3, 0, 2, 1, 0, 0, 1, 2, 0][i % 10]
                - offset
                + (i % 3 if offset else 0),
            )
            detail = [
                dict(kind=a["kind"], qty=sum(j % len(p["ads"]) == k for j in range(n)))
                for k, a in enumerate(p["ads"])
                if a.get("tag", p["tag"]) != p["tag"]
            ]
            items.append(
                dict(
                    name=p["name"],
                    tag=p["tag"],
                    spent=min(p["budget"], 12 + i + offset * 3),
                    fee=round(n * p["estimate"], 2),
                    qty=n,
                    pending=0,
                    ads=detail,
                )
            )
        save_day(
            d,
            dict(
                day=when.date().isoformat(),
                stamp=when.isoformat(),
                items=items,
                demo=True,
            ),
        )
    return reports(d)
