"""Background scrape jobs across one or more marketplaces.

Each marketplace caps how deep a single search goes (Vinted: 10 pages x 96,
Vestiaire: 17 pages x 60). "Deep" mode splits the price range into bands: if a band
still fills the last reachable page, it is split in half (and, once it can't get
narrower, by condition) until each piece fits under the cap.
"""
import random
import threading
import time
import uuid

from scraper import STATUS_IDS, RateLimited

BACKOFF_STEPS = [30, 60, 120, 300]  # seconds to wait after 429/403 before giving up


class Job:
    def __init__(self, clients, params, start=True):
        self.id = uuid.uuid4().hex[:10]
        self.clients = clients          # market name -> client
        self.p = params
        self.items = []
        self._seen = set()
        self.requests = 0
        self.pages_done = 0
        self.bands_done = 0
        self.bands_total = 0
        self.per_market = {m: 0 for m in params["markets"]}
        self.status = "running"   # running | done | stopped | error
        self.message = "Starting…"
        self.warnings = []
        self.started = time.time()
        self.finished = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        if start:
            threading.Thread(target=self._run, daemon=True).start()
        else:  # holder for imported listings only
            self.status, self.message, self.finished = "done", "Imported", time.time()

    # ---- public -------------------------------------------------------------
    def stop(self):
        self._stop.set()

    def snapshot(self, since=0):
        with self._lock:
            return {
                "id": self.id, "status": self.status, "message": self.message,
                "count": len(self.items), "items": self.items[since:],
                "requests": self.requests, "pages_done": self.pages_done,
                "bands_done": self.bands_done, "bands_total": self.bands_total,
                "per_market": dict(self.per_market),
                "warnings": self.warnings[-6:],
                "elapsed": round((self.finished or time.time()) - self.started, 1),
            }

    # ---- internals ----------------------------------------------------------
    def _sleep(self, seconds):
        return self._stop.wait(seconds)  # True if stop was requested

    def _fetch(self, market, page, price_from, price_to, status=None):
        """One search request with polite delay and backoff on rate limiting."""
        client = self.clients[market]
        for i, wait in enumerate([0] + BACKOFF_STEPS):
            if wait:
                self.message = f"{client.NAME} rate limited — backing off {wait}s (attempt {i}/{len(BACKOFF_STEPS)})"
                if self._sleep(wait):
                    return None
            if self.requests and self._sleep(self.p["delay"] * random.uniform(0.8, 1.3)):
                return None
            self.requests += 1
            try:
                return client.search(
                    region=self.p["regions"][market], query=self.p["q"], page=page,
                    order=self.p["order"], price_from=price_from, price_to=price_to,
                    status_ids=self.p["status"] if status is None else status)["items"]
            except RateLimited as e:
                self.warnings.append(str(e))
                self.p["delay"] = min(self.p["delay"] * 1.5, 10)  # slow down for good
        raise RateLimited(f"{client.NAME} still rate limited after backing off; stopping.")

    def import_items(self, market, items):
        """Add listings captured outside the scraper (e.g. the Grailed bookmarklet)."""
        before = len(self.items)
        self._add(market, items, cap=0)
        return len(self.items) - before

    def _add(self, market, items, cap=None):
        cap = self.p["max_items"] if cap is None else cap
        with self._lock:
            for it in items:
                if cap and len(self.items) >= cap:
                    break
                if it["id"] not in self._seen:
                    self._seen.add(it["id"])
                    self.items.append(it)
                    self.per_market[market] = self.per_market.get(market, 0) + 1

    def _full(self):
        return self.p["max_items"] and len(self.items) >= self.p["max_items"]

    def _scrape_pages(self, market, label, price_from, price_to,
                      first_page, last_page, status=None):
        page_size = self.clients[market].PAGE_SIZE
        for page in range(first_page, last_page + 1):
            if self._stop.is_set() or self._full():
                return
            self.message = f"{label} · page {page}"
            items = self._fetch(market, page, price_from, price_to, status)
            if items is None:
                return
            self.pages_done += 1
            self._add(market, items)
            if len(items) < page_size:
                return  # last page of this search

    def _run(self):
        try:
            for market in self.p["markets"]:
                if self._stop.is_set() or self._full():
                    break
                client = self.clients[market]
                if self.p["deep"]:
                    self._run_deep(market)
                else:
                    pages = min(self.p["pages"], client.MAX_PAGES)
                    self._scrape_pages(market, client.NAME, self.p["price_from"],
                                       self.p["price_to"], 1, pages)
            self.status = "stopped" if self._stop.is_set() else "done"
            self.message = ("Stopped" if self._stop.is_set()
                            else "Reached item limit" if self._full() else "Finished")
        except Exception as e:
            self.status = "error"
            self.message = str(e)
        finally:
            self.finished = time.time()

    def _run_deep(self, market):
        client = self.clients[market]
        last = client.MAX_PAGES
        lo = float(self.p["price_from"] or 0)
        hi = float(self.p["price_to"] or 100000)
        # Start from typical price breakpoints instead of halving from 100k,
        # which would waste a dozen+ probe requests before collecting anything.
        cuts = [lo] + [c for c in client.INITIAL_CUTS if lo < c < hi] + [hi]
        # band = (price_from, price_to, status list or None for the user's own filter)
        bands = [(a, b, None) for a, b in zip(cuts, cuts[1:])]
        self.bands_total += len(bands)
        while bands and not self._stop.is_set() and not self._full():
            a, b, status = bands.pop(0)
            label = (f"{client.NAME} {a:g}–{b:g}"
                     + (f" [{STATUS_IDS[status[0]]}]" if status else ""))
            # Probe the last reachable page: if it's full, this band holds more than
            # the site will show, so split it instead of scraping it.
            self.message = f"{label} · checking size"
            probe = self._fetch(market, last, a, b, status)
            if probe is None:
                return
            if len(probe) >= client.PAGE_SIZE:
                if b - a > client.MIN_BAND_WIDTH:
                    mid = round((a + b) / 2, 2)
                    bands[0:0] = [(a, mid, status), (mid, b, status)]
                    self.bands_total += 1
                    continue
                # Many listings share one price: split by condition instead.
                split_by = self.p["status"] or list(STATUS_IDS)
                if status is None and len(split_by) > 1:
                    bands[0:0] = [(a, b, [s]) for s in split_by]
                    self.bands_total += len(split_by) - 1
                    continue
                cap = client.PAGE_SIZE * client.MAX_PAGES
                self.warnings.append(f"{label} still has >{cap} items; some are missed")
            self._add(market, probe)
            self._scrape_pages(market, label, a, b, 1, last - 1, status)
            self.bands_done += 1


class JobStore:
    def __init__(self, clients, keep=20):
        self.clients = clients
        self.jobs = {}
        self.keep = keep

    def start(self, params):
        job = Job(self.clients, params)
        self.jobs[job.id] = job
        for old in list(self.jobs)[:-self.keep]:
            self.jobs[old].stop()
            del self.jobs[old]
        return job

    def get(self, job_id):
        return self.jobs.get(job_id)

    def import_items(self, job_id, market, items):
        """Append to an existing job's results, or start a results set of its own."""
        job = self.jobs.get(job_id)
        if job is None:
            job = Job(self.clients, {"markets": [], "max_items": 0}, start=False)
            self.jobs[job.id] = job
        return job, job.import_items(market, items)
