"""Recent local Shopee offers. Keep only product data, never account or tracking links."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta

from core import BKK, read

DAYS = 7
CAPACITY = 10_000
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


def prune(db, moment):
    """Only trim shared search data. Campaigns keep their own product snapshots."""
    db.execute("DELETE FROM offers WHERE seen < ?", (cutoff(moment),))
    db.execute("""DELETE FROM offers WHERE id IN (
        SELECT id FROM offers ORDER BY seen DESC, id LIMIT -1 OFFSET ?
    )""", (CAPACITY,))
    db.execute("DELETE FROM daily_terms WHERE day < ?", (str(moment.date()),))
    db.execute("DELETE FROM queries WHERE seen < ?", ((moment-timedelta(minutes=30)).isoformat(),))
    db.execute("DELETE FROM title_matches WHERE id NOT IN (SELECT id FROM offers)")


@contextmanager
def database(parent, moment):
    parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(parent / "catalog.sqlite", timeout=5)) as db, db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if not version:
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
        if version < 2:
            db.execute("CREATE TABLE IF NOT EXISTS queries(term TEXT PRIMARY KEY, seen TEXT, ids TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS daily_terms(term TEXT PRIMARY KEY, day TEXT, ids TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS title_matches(
                id TEXT PRIMARY KEY, signature TEXT, category INTEGER)""")
            prune(db, moment)
            db.execute("PRAGMA user_version=2")
        yield db


def record(parent, rows, moment):
    with database(parent, moment) as db:
        upsert(db, rows, moment.isoformat())
        prune(db, moment)


def maintain(parent, moment):
    with database(parent, moment) as db:
        prune(db, moment)


def summary(parent, moment):
    with database(parent, moment) as db:
        count, latest = db.execute("SELECT count(*), max(seen) FROM offers WHERE seen >= ?",
                                   (cutoff(moment),)).fetchone()
    return dict(count=count, latest=latest, days=DAYS, capacity=CAPACITY)


def recent(parent, moment, exclude):
    with database(parent, moment) as db:
        rows = db.execute("SELECT id,seen,data FROM offers WHERE seen >= ? ORDER BY seen DESC,id",
                          (cutoff(moment),))
        return {k: (seen, json.loads(data)) for k, seen, data in rows if k not in exclude}


def query_key(term, job):
    return json.dumps([" ".join(term.casefold().split()), bool(job.get("extra")),
                       bool(job.get("flash"))], ensure_ascii=False)


def claim_daily_terms(parent, terms, job, moment):
    """Claim each Shopee lookup once per Thai day, even across channel restarts.

    Flash Sale is filtered locally. Only Extra Comm changes the Shopee request.
    """
    day = str(moment.date())
    fresh = []
    with database(parent, moment) as db:
        for term in terms:
            key = query_key(term, {"extra": job.get("extra")})
            if db.execute("""INSERT INTO daily_terms(term,day) VALUES(?,?)
                ON CONFLICT(term) DO UPDATE SET day=excluded.day, ids=NULL
                WHERE daily_terms.day < excluded.day""", (key, day)).rowcount:
                fresh.append(term)
    return fresh


def remember_daily_rows(parent, terms, job, moment, rows):
    # Triple Bot merges a batch. Recheck the matching titles for each channel.
    ids = json.dumps(list(dict.fromkeys(key(row) for row in rows if isinstance(row, dict))))
    with database(parent, moment) as db:
        db.executemany("UPDATE daily_terms SET ids=? WHERE day=? AND term=?",
                       [(ids, str(moment.date()), query_key(t, {"extra": job.get("extra")})) for t in terms])


def shared_ids(parent, terms, job, moment):
    names = [query_key(t, {"extra": job.get("extra")}) for t in terms]
    with database(parent, moment) as db:
        found = db.execute("SELECT term,ids FROM daily_terms WHERE day=? AND ids IS NOT NULL",
                           (str(moment.date()),))
        return {k for term, ids in found if term in names for k in json.loads(ids)}


def matches(parent, moment, signatures):
    with database(parent, moment) as db:
        saved = db.execute("SELECT id,signature,category FROM title_matches")
        return {k: category for k, sig, category in saved if signatures.get(k) == sig}


def remember_matches(parent, moment, rows):
    # A single decision per product. A title, keyword or rule change invalidates it.
    with database(parent, moment) as db:
        db.executemany("""INSERT OR REPLACE INTO title_matches
            SELECT id,?,? FROM offers WHERE id=?""", rows)


def remember_query(parent, term, job, items, moment):
    """Only successful pulls are reusable. Store IDs, never a second copy of the feed."""
    ids = list(dict.fromkeys(key(row) for row in items if isinstance(row, dict)))
    with database(parent, moment) as db:
        db.execute("DELETE FROM queries WHERE seen < ?", ((moment-timedelta(minutes=30)).isoformat(),))
        db.execute("INSERT OR REPLACE INTO queries VALUES(?,?,?)",
                   (query_key(term,job),moment.isoformat(),json.dumps(ids)))


def cached_query(parent, term, job, moment):
    with database(parent, moment) as db:
        row = db.execute("SELECT ids FROM queries WHERE term=? AND seen BETWEEN ? AND ?",
                         (query_key(term,job),(moment-timedelta(minutes=30)).isoformat(),moment.isoformat())).fetchone()
        if not row:
            return None
        ids = json.loads(row[0])
        rows = dict(db.execute("SELECT id,data FROM offers WHERE id IN ("+
                               ",".join("?" for _ in ids)+")",ids))
        return [json.loads(rows[k]) for k in ids] if len(rows) == len(ids) else None
