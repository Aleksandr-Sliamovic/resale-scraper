"""SQLite persistence for sourcing: shop products (Sotto Sotto and the shops in shops.py), cached comparables, comps pasted
from the bookmarklet, the sales log and settings. File: data/resale.db (git-ignored).
"""
import json
import os
import sqlite3
import threading
import time

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "resale.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY, data TEXT NOT NULL, first_seen REAL, last_seen REAL,
  available INTEGER, analysis TEXT, analyzed_at REAL);
CREATE TABLE IF NOT EXISTS comps (
  key TEXT, platform TEXT, fetched_at REAL, data TEXT, PRIMARY KEY (key, platform));
CREATE TABLE IF NOT EXISTS pool (
  id TEXT PRIMARY KEY, source TEXT, data TEXT, sold INTEGER, captured_at REAL);
CREATE TABLE IF NOT EXISTS sales (
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT, platform TEXT, brand TEXT, type TEXT,
  title TEXT, buy_cost REAL, predicted_price REAL, predicted_days REAL, list_price REAL,
  listed_at TEXT, sold_at TEXT, sold_price REAL, status TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS saved (
  product_id TEXT PRIMARY KEY, saved_at REAL, listings TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

SALE_FIELDS = ["product_id", "platform", "brand", "type", "title", "buy_cost", "predicted_price",
               "predicted_days", "list_price", "listed_at", "sold_at", "sold_price", "status", "notes"]


class Store:
    def __init__(self, path=DB_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def _q(self, sql, args=(), many=False):
        with self._lock:
            cur = self._db.executemany(sql, args) if many else self._db.execute(sql, args)
            rows = cur.fetchall()
            self._db.commit()
            return rows, cur.lastrowid

    # ---- products -------------------------------------------------------------
    def upsert_products(self, items, now):
        """Insert/update scanned products; returns how many were new."""
        known = {r["id"] for r in self._q("SELECT id FROM products")[0]}
        new = [it for it in items if it["id"] not in known]
        self._q("INSERT INTO products (id, data, first_seen, last_seen, available) VALUES (?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data, last_seen=excluded.last_seen, "
                "available=excluded.available",
                [(it["id"], json.dumps(it, ensure_ascii=False), now, now, int(it["available"]))
                 for it in items], many=True)
        return len(new)

    def mark_missing_unavailable(self, scan_started, prefix):
        """After a full scan of one shop: its products the scan didn't see are sold out."""
        self._q("UPDATE products SET available=0 WHERE last_seen < ? AND id LIKE ?", (scan_started, prefix + "-%"))

    def products(self):
        rows, _ = self._q("SELECT * FROM products")
        out = []
        for r in rows:
            d = json.loads(r["data"])
            d.update(first_seen=r["first_seen"], last_seen=r["last_seen"],
                     available=bool(r["available"]), analyzed_at=r["analyzed_at"],
                     analysis=json.loads(r["analysis"]) if r["analysis"] else None)
            out.append(d)
        return out

    def product(self, pid):
        rows, _ = self._q("SELECT * FROM products WHERE id=?", (pid,))
        if not rows:
            return None
        r = rows[0]
        d = json.loads(r["data"])
        d.update(first_seen=r["first_seen"], available=bool(r["available"]),
                 analyzed_at=r["analyzed_at"],
                 analysis=json.loads(r["analysis"]) if r["analysis"] else None)
        return d

    def save_analysis(self, pid, analysis, now=None):
        self._q("UPDATE products SET analysis=?, analyzed_at=COALESCE(?, analyzed_at) WHERE id=?",
                (json.dumps(analysis, ensure_ascii=False), now, pid))

    # ---- comparables ------------------------------------------------------------
    def get_comps(self, key, platform):
        rows, _ = self._q("SELECT * FROM comps WHERE key=? AND platform=?", (key, platform))
        return (json.loads(rows[0]["data"]), rows[0]["fetched_at"]) if rows else (None, None)

    def put_comps(self, key, platform, data, now):
        self._q("INSERT OR REPLACE INTO comps VALUES (?,?,?,?)",
                (key, platform, now, json.dumps(data, ensure_ascii=False)))

    def add_pool(self, items, now):
        known = {r["id"] for r in self._q("SELECT id FROM pool")[0]}
        self._q("INSERT OR REPLACE INTO pool VALUES (?,?,?,?,?)",
                [(it["id"], it["source"], json.dumps(it, ensure_ascii=False), int(bool(it.get("sold"))), now)
                 for it in items], many=True)
        return sum(1 for it in items if it["id"] not in known)

    def pool(self):
        rows, _ = self._q("SELECT data, captured_at FROM pool")
        return [dict(json.loads(r["data"]), captured_at=r["captured_at"]) for r in rows]

    def pool_counts(self):
        rows, _ = self._q("SELECT source, sold, COUNT(*) n FROM pool GROUP BY source, sold")
        return [dict(r) for r in rows]

    # ---- sales log ----------------------------------------------------------------
    def sales(self):
        return [dict(r) for r in self._q("SELECT * FROM sales ORDER BY id DESC")[0]]

    def add_sale(self, rec):
        cols = [f for f in SALE_FIELDS if f in rec]
        _, rowid = self._q(f"INSERT INTO sales ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                           [rec[c] for c in cols])
        return rowid

    def update_sale(self, sid, rec):
        cols = [f for f in SALE_FIELDS if f in rec]
        if cols:
            self._q(f"UPDATE sales SET {','.join(c + '=?' for c in cols)} WHERE id=?",
                    [rec[c] for c in cols] + [sid])

    def delete_sale(self, sid):
        self._q("DELETE FROM sales WHERE id=?", (sid,))

    # ---- saved items ("favourites") ----------------------------------------------------
    # listings: {platform: {title, description, tags, source}} — only the texts the user edited
    # or Claude wrote; other platforms fall back to the template at read time.
    def saved(self):
        rows, _ = self._q("SELECT * FROM saved ORDER BY saved_at DESC")
        return [{"product_id": r["product_id"], "saved_at": r["saved_at"], "notes": r["notes"] or "",
                 "listings": json.loads(r["listings"] or "{}")} for r in rows]

    def saved_one(self, pid):
        rows, _ = self._q("SELECT * FROM saved WHERE product_id=?", (pid,))
        if not rows:
            return None
        r = rows[0]
        return {"product_id": pid, "saved_at": r["saved_at"], "notes": r["notes"] or "",
                "listings": json.loads(r["listings"] or "{}")}

    def saved_ids(self):
        return {r["product_id"] for r in self._q("SELECT product_id FROM saved")[0]}

    def save_item(self, pid, now):
        self._q("INSERT OR IGNORE INTO saved (product_id, saved_at, listings, notes) VALUES (?,?,'{}','')",
                (pid, now))

    def unsave_item(self, pid):
        self._q("DELETE FROM saved WHERE product_id=?", (pid,))

    def update_saved(self, pid, platform=None, listing=None, notes=None):
        """Store one platform's listing text (listing=None resets it to the template) and/or notes."""
        with self._lock:
            row = self._db.execute("SELECT listings FROM saved WHERE product_id=?", (pid,)).fetchone()
            if not row:
                return False
            listings = json.loads(row["listings"] or "{}")
            if platform:
                if listing is None:
                    listings.pop(platform, None)
                else:
                    listings[platform] = listing
            self._db.execute("UPDATE saved SET listings=?, notes=COALESCE(?, notes) WHERE product_id=?",
                             (json.dumps(listings, ensure_ascii=False), notes, pid))
            self._db.commit()
            return True

    # ---- settings / meta -------------------------------------------------------------
    def get_settings(self):
        rows, _ = self._q("SELECT value FROM settings WHERE key='settings'")
        return json.loads(rows[0]["value"]) if rows else {}

    def put_settings(self, value):
        self._q("INSERT OR REPLACE INTO settings VALUES ('settings', ?)", (json.dumps(value),))

    def meta(self, key, value=None):
        if value is None:
            rows, _ = self._q("SELECT value FROM meta WHERE key=?", (key,))
            return json.loads(rows[0]["value"]) if rows else None
        self._q("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value)))


def now():
    return time.time()
