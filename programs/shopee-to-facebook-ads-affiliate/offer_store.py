"""Recent local Shopee offers. Keep only product data, never account or tracking links."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta

from core import BKK, read

DAYS = 7
FIELDS = ("shopId", "itemId", "name", "price", "commissionRate", "discountPct",
          "stock", "status", "stockCount", "img", "monthlySold", "historicalSold",
          "isFlashSale", "isCommXtra", "rating")


def key(row):
    return f'{row.get("shopId")}-{row.get("itemId")}'


def cutoff(moment):
    return (moment - timedelta(days=DAYS)).isoformat()


def upsert(db, rows, seen):
    records = []
    for row in rows:
        if not isinstance(row, dict) or not all(str(row.get(k)).isdigit() for k in ("shopId","itemId")):
            continue
        value = {k: row[k] for k in FIELDS if k in row}
        records.append((key(row), seen, json.dumps(value, ensure_ascii=False)))
    db.executemany("""INSERT INTO offers VALUES (?,?,?)
        ON CONFLICT(id) DO UPDATE SET seen=excluded.seen, data=excluded.data
        WHERE excluded.seen >= offers.seen""", records)


@contextmanager
def database(parent, moment):
    parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(parent / "catalog.sqlite", timeout=5)) as db, db:
        if not db.execute("PRAGMA user_version").fetchone()[0]:
            db.execute("CREATE TABLE IF NOT EXISTS offers(id TEXT PRIMARY KEY, seen TEXT, data TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS recent ON offers(seen)")
            # Import once. New jobs save each fetched batch separately.
            for path in parent.glob("*/feed.json"):
                try:
                    job = read(path.with_name("job.json"))
                    if job.get("mode") != "codex" or job.get("catalog_only"):
                        continue
                    seen = datetime.fromisoformat(job["created"]).astimezone(BKK).isoformat()
                    if cutoff(moment) <= seen <= moment.isoformat():
                        upsert(db, read(path), seen)
                except (OSError, KeyError, ValueError, TypeError):
                    continue
            db.execute("PRAGMA user_version=1")
        yield db


def record(parent, rows, moment):
    with database(parent, moment) as db:
        upsert(db, rows, moment.isoformat())
        db.execute("DELETE FROM offers WHERE seen < ?", (cutoff(moment),))


def summary(parent, moment):
    with database(parent, moment) as db:
        count, latest = db.execute("SELECT count(*), max(seen) FROM offers WHERE seen >= ?",
                                   (cutoff(moment),)).fetchone()
    return dict(count=count, latest=latest, days=DAYS)


def recent(parent, moment, exclude):
    with database(parent, moment) as db:
        rows = db.execute("SELECT id,seen,data FROM offers WHERE seen >= ? ORDER BY seen DESC,id",
                          (cutoff(moment),))
        return {k: (seen, json.loads(data)) for k, seen, data in rows if k not in exclude}
