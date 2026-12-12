"""Vestiaire Collective search client.

Uses the same JSON search request the Vestiaire website makes from its search page
(no account or API key). Vestiaire returns at most 17 pages of 60 (1,020 items)
per search; a request past that answers HTTP 400.
"""
import json
import threading
import time
import uuid

from curl_cffi import requests

from scraper import RateLimited

SEARCH_URL = "https://search.vestiairecollective.com/v1/product/search"
IMAGE_BASE = "https://images.vestiairecollective.com/images/resized/w=420,q=75,f=auto,"

# region -> (site subdomain, country, currency, language)
REGIONS = {
    "us": ("us", "US", "USD", "us"),
    "nl": ("www", "NL", "EUR", "en"),
    "uk": ("uk", "GB", "GBP", "en"),
    "fr": ("fr", "FR", "EUR", "fr"),
    "de": ("de", "DE", "EUR", "de"),
    "it": ("it", "IT", "EUR", "it"),
    "es": ("es", "ES", "EUR", "es"),
}

SORTS = {
    "relevance": "relevance",
    "newest_first": "recency",
    "price_low_to_high": "price-asc",
    "price_high_to_low": "price-desc",
}

UNIVERSES = {"women": "1", "men": "2"}

# The UI uses Vinted's condition ids; map them to Vestiaire's.
CONDITIONS = {"6": "1", "1": "2", "2": "3", "3": "4", "4": "5"}

FIELDS = ["name", "brand", "price", "discount", "link", "sold", "likes",
          "pictures", "size", "condition", "createdAt", "country"]


class VestiaireClient:
    NAME = "Vestiaire"
    PAGE_SIZE = 60
    MAX_PAGES = 17
    MIN_BAND_WIDTH = 2
    INITIAL_CUTS = [25, 50, 75, 100, 150, 200, 300, 500, 1000, 2000, 5000]
    SESSION_TTL = 30 * 60

    def __init__(self):
        self._sessions = {}
        self._lock = threading.Lock()
        self._device_id = str(uuid.uuid4())

    def _session(self, sub, force=False):
        with self._lock:
            cached = self._sessions.get(sub)
            if cached and not force and time.time() - cached[1] < self.SESSION_TTL:
                return cached[0]
            s = requests.Session(impersonate="chrome")
            s.get(f"https://{sub}.vestiairecollective.com/", timeout=20)
            self._sessions[sub] = (s, time.time())
            return s

    def search(self, region="us", query="", page=1, order="newest_first",
               price_from=None, price_to=None, status_ids=None, sold=False, gender=None):
        """sold=True searches items that have already sold (real sale prices)."""
        sub, country, currency, language = REGIONS.get(region, REGIONS["us"])
        filters = {}
        price = {}
        if price_from not in (None, ""):
            price[">="] = int(round(float(price_from) * 100))
        if price_to not in (None, ""):
            price["<="] = int(round(float(price_to) * 100))
        if price:
            filters["price"] = price
        conds = [CONDITIONS[s] for s in status_ids or [] if s in CONDITIONS]
        if conds:
            filters["condition.id"] = conds
        if sold:
            filters["sold"] = True
        if gender in UNIVERSES:
            filters["universe.id"] = [UNIVERSES[gender]]

        body = {
            "pagination": {"offset": (int(page) - 1) * self.PAGE_SIZE, "limit": self.PAGE_SIZE},
            "fields": FIELDS,
            "facets": {"fields": [], "stats": []},
            "q": query or None,
            "sortBy": SORTS.get(order, "recency"),
            "filters": filters,
            "locale": {"country": country, "currency": currency,
                       "language": language, "sizeType": country},
            "mySizes": None,
        }
        origin = f"https://{sub}.vestiairecollective.com"
        last = None
        for attempt in range(2):
            s = self._session(sub, force=attempt > 0)
            r = s.post(SEARCH_URL, data=json.dumps(body), timeout=25, headers={
                "Content-Type": "application/json", "Accept": "application/json",
                "Origin": origin, "Referer": origin + "/",
                "x-deviceid": self._device_id, "x-usecase": "plpStandard"})
            last = r.status_code
            if r.status_code == 200:
                data = r.json()
                items = [self._normalize(i, origin) for i in data.get("items") or []]
                return {"items": items, "page": int(page),
                        "total": (data.get("paginationStats") or {}).get("totalHits")}
            if r.status_code == 400 and int(page) > self.MAX_PAGES - 1:
                return {"items": [], "page": int(page), "total": None}  # past the cap
            if r.status_code == 429:
                raise RateLimited("Vestiaire returned HTTP 429 (too many requests)")
        if last == 403:
            raise RateLimited("Vestiaire returned HTTP 403 (blocked)")
        raise RuntimeError(f"Vestiaire returned HTTP {last}")

    @staticmethod
    def _normalize(it, origin):
        price = it.get("price") or {}
        brand = (it.get("brand") or {}).get("name")
        pics = it.get("pictures") or []
        discount = it.get("discount") or {}
        original = (discount.get("originalPrice") or {}).get("cents")
        return {
            "source": "vestiaire",
            "id": f"vc-{it.get('id')}",
            "title": " ".join(x for x in (brand, it.get("name")) if x),
            "brand": brand,
            "size": (it.get("size") or {}).get("label"),
            "condition": (it.get("condition") or {}).get("label"),
            "price": price["cents"] / 100 if price.get("cents") is not None else None,
            "total_price": None,
            "original_price": original / 100 if original else None,
            "currency": price.get("currency"),
            "favourites": it.get("likes") or 0,
            "photo": IMAGE_BASE + pics[0] if pics else None,
            "url": origin + (it.get("link") or ""),
            "description": it.get("name"),
            "ships_from": it.get("country"),
            "sold": it.get("sold", False),
        }
