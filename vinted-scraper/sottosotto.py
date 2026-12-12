"""Sotto Sotto (sottosotto.it) catalog client.

Sotto Sotto is a Shopify store, so the whole catalog is available as JSON at
/products.json?limit=250&page=N (the standard public Shopify storefront feed, allowed by
its robots.txt). One page = 250 products; the catalog is ~35 pages.
"""
import html
import re

from curl_cffi import requests

from scraper import RateLimited
from vocab import COLORS, detect_type, refine_type

BASE = "https://www.sottosotto.it"
PAGE_LIMIT = 250

SEASONS = {"autunno_inverno": "FW", "autunno-inverno": "FW", "primavera_estate": "SS",
           "primavera-estate": "SS"}
CATEGORIES = {"abbigliamento": "clothing", "scarpe": "shoes", "borse": "bags", "accessori": "accessories"}


class SottoSottoClient:
    # Same paging interface as the shops in shops.py (start / fetch / describe).
    KEY, NAME, PREFIX = "sottosotto", "Sotto Sotto", "ss"
    FULL_CATALOG = True
    MIN_DELAY = 0

    def __init__(self):
        self._s = None

    def _session(self):
        if self._s is None:
            self._s = requests.Session(impersonate="chrome")
        return self._s

    def start(self):
        return {"p": 1}

    def describe(self, cur):
        return f"page {cur['p']}"

    def fetch(self, cur):
        items = self.fetch_page(cur["p"])
        return items, ({"p": cur["p"] + 1} if items else None)

    def fetch_page(self, page):
        r = self._session().get(f"{BASE}/products.json",
                                params={"limit": PAGE_LIMIT, "page": int(page)}, timeout=30)
        if r.status_code in (429, 403):
            raise RateLimited(f"Sotto Sotto returned HTTP {r.status_code}")
        if r.status_code != 200:
            raise RuntimeError(f"Sotto Sotto returned HTTP {r.status_code}")
        return [self.normalize(p) for p in r.json().get("products") or []]

    @staticmethod
    def normalize(p):
        tags = p.get("tags") or []
        tagmap = {}
        for t in tags:
            if "_" in t:
                k, v = t.split("_", 1)
                tagmap.setdefault(k.lower(), []).append(v)

        title = (p.get("title") or "").strip()
        vendor = (p.get("vendor") or "").strip(" *")
        brand = vendor.title() if vendor.isupper() else vendor
        type_ = detect_type(*(tagmap.get("subcategory") or []), p.get("product_type"),
                            title[len(vendor):] if title.lower().startswith(vendor.lower()) else title,
                            *(tagmap.get("collezione") or []))
        category = CATEGORIES.get((tagmap.get("categoria") or [""])[0].lower())

        season = None
        for t in tags:
            key = t.lower().replace("stagione_", "")
            if key in SEASONS:
                season = SEASONS[key]
                break
        year = (tagmap.get("year") or [None])[0]
        gender = {"donna": "women", "uomo": "men"}.get((tagmap.get("gender") or [""])[0].lower())
        colors = [COLORS.get(c.lower(), c.lower()) for c in tagmap.get("colore") or []]

        # Which option holds the size ("Taglia"/"Size"); the rest is colour.
        opt_names = [o.get("name", "").lower() for o in p.get("options") or []]
        size_idx = next((i for i, n in enumerate(opt_names) if n in ("taglia", "size", "misura")), None)
        variants = []
        for v in p.get("variants") or []:
            size = v.get(f"option{size_idx + 1}") if size_idx is not None else None
            variants.append({"size": size, "price": _f(v.get("price")),
                             "compare_at": _f(v.get("compare_at_price")),
                             "available": bool(v.get("available"))})
        avail = [v for v in variants if v["available"]] or variants
        price = min((v["price"] for v in avail if v["price"]), default=None)
        retail = max((v["compare_at"] for v in avail if v["compare_at"]), default=None)
        if retail and price and retail <= price:
            retail = None

        body = html.unescape(re.sub(r"<[^>]+>", " ", p.get("body_html") or ""))
        details = re.sub(r"\s+", " ", body).strip()[:600]
        type_ = refine_type(type_, details)
        return {
            "id": f"ss-{p.get('id')}",
            "title": title,
            "brand": brand,
            "type": type_,
            "category": category,
            "gender": gender,
            "season": season,
            "year": int(year) if year and str(year).isdigit() else None,
            "colors": colors,
            "sizes": sorted({v["size"] for v in variants if v["available"] and v["size"]}),
            "price": price,
            "retail": retail,
            "discount": round(100 * (1 - price / retail)) if price and retail else 0,
            "currency": "EUR",
            "available": any(v["available"] for v in variants),
            "photos": [i.get("src") for i in (p.get("images") or [])[:8] if i.get("src")],
            "url": f"{BASE}/en/products/{p.get('handle')}",
            "details": details,
            "published_at": p.get("published_at"),
            "source": "sottosotto",
            "shop": "Sotto Sotto",
        }


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


if __name__ == "__main__":
    items = SottoSottoClient().fetch_page(1)
    print(len(items), "items")
    for it in items[:8]:
        print(it["brand"], "|", it["type"], "|", it["season"], it["year"], "|", it["sizes"],
              it["price"], it["retail"], f"-{it['discount']}%")
