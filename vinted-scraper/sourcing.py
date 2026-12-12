"""Background tasks for the sourcing page.

scan     — read the chosen shops' catalogs (Sotto Sotto ~35 JSON pages; the others in shops.py)
           into the store, one shop after another, and flag new items.
analyze  — for chosen products, fetch comparables (Vinted active, Vestiaire sold + active),
           cached per brand/type/gender so items that share them cost no extra requests, then
           run the profit model. Grailed/Sellpy comps come only from bookmarklet pastes.
recompute — re-run the profit model from cached comps (no requests): after settings change,
           new pasted comps or new sales-log entries.

One task runs at a time. Requests use the same polite delay and 429/403 backoff as jobs.py.
"""
import random
import threading
import time
import uuid

import pricing
import vestiaire
from jobs import BACKOFF_STEPS
from scraper import RateLimited
from shops import SkipPage
from vocab import GENDER_WORDS, fold, search_term

# site region / Vestiaire locale language -> language of the search word
LANG = {"nl": "nl", "be": "nl", "fr": "fr", "de": "de", "at": "de", "it": "it", "uk": "en", "us": "en",
        "en": "en", "es": "en"}


def comp_key(p):
    return "|".join(["v2", fold(p.get("brand")), p.get("type") or "", p.get("gender") or ""])


class Task:
    def __init__(self, kind):
        self.id = uuid.uuid4().hex[:10]
        self.kind = kind
        self.status = "running"
        self.message = "Starting…"
        self.done = 0
        self.total = 0
        self.requests = 0
        self.new_items = 0
        self.warnings = []
        self.started = time.time()
        self.finished = None
        self.stop_event = threading.Event()

    def snapshot(self):
        return {k: getattr(self, k) for k in ("id", "kind", "status", "message", "done", "total",
                                              "requests", "new_items")} | {
            "warnings": self.warnings[-5:],
            "elapsed": round((self.finished or time.time()) - self.started, 1)}


class Sourcing:
    def __init__(self, store, shops, clients):
        self.store = store
        self.shops = {s.KEY: s for s in shops}   # Sotto Sotto + shops.SHOPS, scanned on request
        self.clients = clients        # {"vinted": VintedClient, "vestiaire": VestiaireClient}
        self.task = None
        self.delay = 2.0              # don't go below 2 s (Vinted 429s at 1 s)
        self._lock = threading.Lock()

    # ---- settings / learning ---------------------------------------------------------
    def settings(self):
        return pricing.merged_settings(self.store.get_settings())

    def learned(self):
        return pricing.learning(self.store.sales())

    # ---- task control -----------------------------------------------------------------
    def _start(self, kind, fn, *args):
        with self._lock:
            if self.task and self.task.status == "running":
                raise RuntimeError(f"A {self.task.kind} is already running.")
            task = self.task = Task(kind)

        def run():
            try:
                fn(task, *args)
                task.status = "stopped" if task.stop_event.is_set() else "done"
                if task.status == "stopped":
                    task.message = "Stopped"
            except Exception as e:
                task.status, task.message = "error", str(e)
            finally:
                task.finished = time.time()

        threading.Thread(target=run, daemon=True).start()
        return task

    def stop(self):
        if self.task:
            self.task.stop_event.set()

    def _call(self, task, label, fn, min_delay=0):
        """One request with jittered delay and backoff on rate limiting (None if stopped)."""
        for i, wait in enumerate([0] + BACKOFF_STEPS):
            if wait:
                task.message = f"{label}: rate limited — backing off {wait}s"
                if task.stop_event.wait(wait):
                    return None
            if task.requests and task.stop_event.wait(max(self.delay, min_delay) * random.uniform(0.8, 1.3)):
                return None
            task.requests += 1
            try:
                return fn()
            except RateLimited as e:
                task.warnings.append(str(e))
                self.delay = min(self.delay * 1.5, 10)
        raise RateLimited(f"{label}: still rate limited after backing off; stopping.")

    # ---- scan ---------------------------------------------------------------------------
    def scan_meta(self, key):
        """{"first": time of this shop's first scan, "last": its latest completed scan}."""
        m = self.store.meta(f"scan:{key}")
        if m is None and key == "sottosotto":   # stored before there were several shops
            m = {"first": self.store.meta("first_scan"), "last": self.store.meta("last_scan")}
        return m or {"first": None, "last": None}

    def start_scan(self, keys):
        keys = [k for k in keys if k in self.shops] or ["sottosotto"]
        return self._start("scan", self._scan, keys)

    def _scan(self, task, keys):
        summary = []
        for n, key in enumerate(keys, 1):
            shop = self.shops[key]
            started, seen, new_before = time.time(), 0, task.new_items
            cur, prefix = shop.start(), f"{len(keys) > 1 and f'({n}/{len(keys)}) ' or ''}{shop.NAME}"
            while cur is not None:
                if task.stop_event.is_set():
                    return
                task.message = f"{prefix} · {shop.describe(cur)}"
                try:
                    res = self._call(task, shop.NAME, lambda: shop.fetch(cur), shop.MIN_DELAY)
                except SkipPage as e:          # one bad page doesn't end the scan
                    task.warnings.append(str(e))
                    task.done += 1
                    cur = e.next_cursor
                    continue
                if res is None:
                    return
                items, cur = res
                if items:
                    task.new_items += self.store.upsert_products(items, started)
                    seen += len(items)
                task.done += 1
            meta = self.scan_meta(key)
            if shop.FULL_CATALOG:
                self.store.mark_missing_unavailable(started, shop.PREFIX)
            if meta["first"] is None:     # everything is "new" on a shop's first scan; don't flag it all
                meta["first"] = started
                task.new_items = new_before
                summary.append(f"{shop.NAME} {seen} products (first scan)")
            else:
                summary.append(f"{shop.NAME} {seen} products, {task.new_items - new_before} new")
            meta["last"] = started
            self.store.meta(f"scan:{key}", meta)
            task.message = "Scanned " + "; ".join(summary)

    # ---- analyze ---------------------------------------------------------------------------
    def start_analyze(self, ids):
        return self._start("analyze", self._analyze, list(ids))

    def _raw_comps(self, task, product, settings, fetch=True):
        """Cached search results for this product's brand/type/gender (fetching stale ones)."""
        key = comp_key(product)
        max_age = settings["comps_max_age_hours"] * 3600
        vr, cr = settings["vinted_region"], settings["vestiaire_region"]
        q_local = f"{product['brand']} {search_term(product.get('type'), LANG.get(vr, 'en'))}".strip()
        if product.get("gender") == "men":   # Vinted can't filter gender reliably; most listings are women's
            q_local += " " + GENDER_WORDS["men"]["search"].get(LANG.get(vr, "en"), "men")
        vc_lang = (vestiaire.REGIONS.get(cr) or vestiaire.REGIONS["nl"])[3]
        q_en = f"{product['brand']} {search_term(product.get('type'), LANG.get(vc_lang, 'en'))}".strip()
        new = ["6", "1"]   # Vinted ids for new with / without tags (Vestiaire maps them)
        searches = {
            "vinted": ("Vinted", lambda: self.clients["vinted"].search(
                region=vr, query=q_local, order="relevance", status_ids=new)),
            "vestiaire_sold": ("Vestiaire sold", lambda: self.clients["vestiaire"].search(
                region=cr, query=q_en, order="relevance", sold=True, gender=product.get("gender"))),
            "vestiaire": ("Vestiaire", lambda: self.clients["vestiaire"].search(
                region=cr, query=q_en, order="relevance", status_ids=new, gender=product.get("gender"))),
        }
        out = {}
        for name, (label, fn) in searches.items():
            data, fetched = self.store.get_comps(key, name)
            if fetch and (data is None or time.time() - fetched > max_age):
                if task.stop_event.is_set():
                    return None
                task.message = f"{product['brand']} {product.get('type') or ''} · {label}"
                try:
                    res = self._call(task, label, fn)
                except RateLimited:
                    raise
                except Exception as e:
                    task.warnings.append(f"{label} ({q_en}): {e}")
                    res = None
                if res is None and task.stop_event.is_set():
                    return None
                if res is not None:
                    data = {"items": res.get("items", []), "total": res.get("total"), "query": q_local
                            if name == "vinted" else q_en}
                    self.store.put_comps(key, name, data, time.time())
            out[name] = data or {}
        return out

    def _analyze(self, task, ids):
        settings, learned, pool = self.settings(), self.learned(), self.store.pool()
        products = [p for p in (self.store.product(i) for i in ids) if p]
        # Group so that each brand/type/gender is searched once.
        products.sort(key=comp_key)
        task.total = len(products)
        for p in products:
            if task.stop_event.is_set():
                return
            raw = self._raw_comps(task, p, settings)
            if raw is None:
                return
            self.store.save_analysis(p["id"], pricing.analyze(p, raw, pool, settings, learned), time.time())
            task.done += 1
        task.message = f"Analyzed {task.done} items ({task.requests} requests)"

    # ---- recompute (no network) ---------------------------------------------------------
    def recompute(self, ids=None):
        settings, learned, pool = self.settings(), self.learned(), self.store.pool()
        n = 0
        for p in self.store.products():
            if not p.get("analysis") or (ids and p["id"] not in ids):
                continue
            raw = self._raw_comps(None, p, settings, fetch=False)
            self.store.save_analysis(p["id"], pricing.analyze(p, raw, pool, settings, learned))
            n += 1
        return n
