"""Outlet shops scanned for sourcing, besides Sotto Sotto (sottosotto.py).

Every shop client exposes KEY, NAME, PREFIX (id prefix, unique per shop), FULL_CATALOG (a full
scan sees every product, so products missing from it can be marked sold out), MIN_DELAY, and
    start() -> cursor
    fetch(cursor) -> (items, next_cursor or None)
    describe(cursor) -> short label for the status line
so `sourcing.py` can page through any of them with one request per fetch(). Items use the same
fields as Sotto Sotto items (see sottosotto.normalize), with prices in EUR.

What each one reads, and why that is allowed by the shop's robots.txt:
- Bessette, Italist: Shopify stores; the public /products.json feed (Italist per collection,
  capped by Shopify at 25 000 products per collection).
- Miinto: page 1 of every "…/sale" landing page listed in its sitemap (robots.txt disallows ?page=).
- Otrium: its category pages (server-rendered listing state, 72 products per page).
- Vitkac: its sale category pages (90 per page; Crawl-delay 2 s is respected).
Giglio is not here: every request gets an Akamai bot-check page, and that is not bypassed.
"""
import html
import json
import re

from curl_cffi import requests

from scraper import RateLimited
from vocab import category_of, classify, fold, refine_type


class SkipPage(Exception):
    """One page of a scan failed (not a block): the scan warns and goes on at `next_cursor`."""

    def __init__(self, message, next_cursor):
        super().__init__(message)
        self.next_cursor = next_cursor


class _Shop:
    KEY = NAME = PREFIX = BASE = ""
    FULL_CATALOG = True
    MIN_DELAY = 0

    def __init__(self):
        self._s = None

    def _get(self, url, **kw):
        if self._s is None:
            self._s = requests.Session(impersonate="chrome")
        r = self._s.get(url, timeout=30, **kw)
        if r.status_code in (429, 403):
            raise RateLimited(f"{self.NAME} returned HTTP {r.status_code}")
        if r.status_code != 200:
            raise RuntimeError(f"{self.NAME} returned HTTP {r.status_code} for {url}")
        if "bm-verify" in r.text[:3000] or "cf-chl" in r.text[:3000]:
            raise RateLimited(f"{self.NAME} answered with a bot check")
        return r

    def item(self, **fields):
        """Fill the common fields every product has."""
        price, retail = fields.get("price"), fields.get("retail")
        if retail and price and retail <= price:
            retail = None
        type_ = fields.get("type")
        out = {"title": "", "brand": "", "type": type_, "category": category_of(type_), "gender": None,
               "season": None, "year": None, "colors": [], "sizes": [], "currency": "EUR", "available": True,
               "photos": [], "url": "", "details": "", "published_at": None}
        out.update(fields)
        out.update(retail=retail, source=self.KEY, shop=self.NAME,
                   discount=round(100 * (1 - price / retail)) if price and retail else 0)
        out["id"] = f"{self.PREFIX}-{fields['id']}"
        return out


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _gender(*texts):
    t = " " + fold(" ".join(x for x in texts if x)) + " "
    if re.search(r"\b(women|womens|woman|dames|donna|damen|femme)\b", t):
        return "women"
    if re.search(r"\b(men|mens|man|heren|uomo|herren|homme)\b", t):
        return "men"
    return None


def _strip_brand(title, brand):
    if brand and fold(title).startswith(fold(brand)):
        return title[len(brand):].strip(" -–—|")
    return title


# ---- Shopify stores ------------------------------------------------------------------------
class ShopifyShop(_Shop):
    PAGE_LIMIT = 250
    MAX_PAGES = 100            # Shopify refuses page × limit > 25 000
    COLLECTIONS = [None]       # None = the whole store's /products.json
    BASE_CURRENCY = "EUR"      # currency of the prices in /products.json

    def __init__(self):
        super().__init__()
        self.rate = 1.0

    def start(self):
        return {"step": "rate"} if self.BASE_CURRENCY != "EUR" else {"c": 0, "p": 1}

    def describe(self, cur):
        if cur.get("step") == "rate":
            return "exchange rate"
        coll = self.COLLECTIONS[cur["c"]]
        return f"{coll + ' · ' if coll else ''}page {cur['p']}"

    def fetch(self, cur):
        if cur.get("step") == "rate":
            # The rate Shopify itself uses to show this store's prices in EUR to a Dutch visitor.
            m = re.search(r'Shopify\.currency\s*=\s*\{"active":"EUR","rate":"([0-9.]+)"',
                          self._get(self.BASE + "/").text)
            if not m:
                raise RuntimeError(f"{self.NAME}: could not read its EUR exchange rate")
            self.rate = float(m.group(1))
            return [], {"c": 0, "p": 1}
        coll = self.COLLECTIONS[cur["c"]]
        path = f"/collections/{coll}/products.json" if coll else "/products.json"
        prods = self._get(self.BASE + path, params={"limit": self.PAGE_LIMIT, "page": cur["p"]}).json()
        prods = prods.get("products") or []
        items = [it for it in (self.normalize(p, coll) for p in prods) if it]
        if len(prods) == self.PAGE_LIMIT and cur["p"] < self.MAX_PAGES:
            nxt = {"c": cur["c"], "p": cur["p"] + 1}
        elif cur["c"] + 1 < len(self.COLLECTIONS):
            nxt = {"c": cur["c"] + 1, "p": 1}
        else:
            nxt = None
        return items, nxt

    def normalize(self, p, collection=None):
        brand = (p.get("vendor") or "").strip(" *")
        if brand.isupper() and len(brand) > 4:
            brand = brand.title()
        title = (p.get("title") or "").strip()
        title = re.sub(r"\s+[—–]\s+[^—–]+$", "", title)             # "… — White" colour suffix
        title = _strip_brand(title, brand) or title
        tags = p.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        body = html.unescape(re.sub(r"<[^>]+>", " ", p.get("body_html") or ""))
        details = re.sub(r"\s+", " ", body).strip()[:600]
        type_ = classify(title, p.get("product_type"), brands=(brand,))
        type_ = refine_type(type_, details)
        variants = p.get("variants") or []
        avail = [v for v in variants if v.get("available")] or variants
        price = min((_f(v.get("price")) for v in avail if _f(v.get("price"))), default=None)
        retail = max((_f(v.get("compare_at_price")) for v in avail if _f(v.get("compare_at_price"))), default=None)
        if price is None:
            return None
        opt_names = [fold(o.get("name", "")) for o in p.get("options") or []]
        size_idx = next((i for i, n in enumerate(opt_names) if n in ("size", "taglia", "maat", "groesse")), None)
        sizes = sorted({v.get(f"option{size_idx + 1}") for v in variants
                        if size_idx is not None and v.get("available") and v.get(f"option{size_idx + 1}")})
        return self.item(
            id=p.get("id"), title=title, brand=brand, type=type_,
            gender=_gender(collection or "", " ".join(tags), p.get("product_type") or ""),
            sizes=sizes, price=round(price * self.rate, 2),
            retail=round(retail * self.rate, 2) if retail else None,
            available=any(v.get("available") for v in variants),
            photos=[i.get("src") for i in (p.get("images") or [])[:8] if i.get("src")],
            url=f"{self.BASE}/products/{p.get('handle')}", details=details,
            published_at=p.get("published_at"))


class BessetteClient(ShopifyShop):
    KEY, NAME, PREFIX, BASE = "bessette", "Bessette", "bs", "https://shopbessette.com"
    BASE_CURRENCY = "GBP"      # London store; converted at Shopify's own EUR rate


class ItalistClient(ShopifyShop):
    KEY, NAME, PREFIX, BASE = "italist", "Italist", "it", "https://www.italist.com"
    # /products.json of the whole store is empty; its collections' feeds work. In EUR for NL.
    COLLECTIONS = ["clothing-women", "shoes-women", "bags-women", "clothing-men", "shoes-men", "bags-men"]
    FULL_CATALOG = False       # each collection is capped at 25 000 products


# ---- Miinto ----------------------------------------------------------------------------------
class MiintoClient(_Shop):
    KEY, NAME, PREFIX, BASE = "miinto", "Miinto", "mi", "https://www.miinto.nl"
    FULL_CATALOG = False       # only page 1 of each sale page (robots.txt disallows ?page=)
    SKIP = re.compile(r"kind|jongens|meisjes|baby|vintage|pre-owned|sieraden|oorbellen|ringen|kettingen|"
                      r"armband|lingerie|nachtkleding|pyjama|sokken|ondergoed|koffers|zonnebril|parfum")

    def __init__(self):
        super().__init__()
        self.pages = []

    def start(self):
        return {"i": -1}

    def describe(self, cur):
        if cur["i"] < 0:
            return "sitemap"
        return f"{self.pages[cur['i']].replace(self.BASE, '')} ({cur['i'] + 1}/{len(self.pages)})"

    def fetch(self, cur):
        if cur["i"] < 0:
            locs = re.findall(r"<loc>([^<]+)</loc>", self._get(self.BASE + "/sitemap.xml").text)
            urls = []
            for sm in locs:            # a sitemap index -> its parts
                if sm.endswith(".xml"):
                    urls += re.findall(r"<loc>([^<]+)</loc>", self._get(sm).text)
                else:
                    urls.append(sm)
            # The sitemap has a few broken entries ("/dames-hoge laarzen/sale" gives HTTP 400); the
            # page itself lives at the hyphenated slug.
            urls = {html.unescape(u).strip().replace(" ", "-") for u in urls}
            self.pages = sorted({u for u in urls if u.endswith("/sale") and not self.SKIP.search(u)},
                                key=lambda u: (u.count("/"), u))   # category pages before brand ones
            return [], ({"i": 0} if self.pages else None)
        url = self.pages[cur["i"]]
        nxt = {"i": cur["i"] + 1} if cur["i"] + 1 < len(self.pages) else None
        try:
            t = self._get(url).text
        except RuntimeError as e:      # 404/400/500 on one page; blocks still raise RateLimited
            raise SkipPage(f"{e} — skipped", nxt)
        marker = "__PLP_PRELOADED_STATE__ = JSON.stringify("
        i = t.find(marker)
        if i < 0:
            raise SkipPage(f"Miinto page without a product list, skipped ({url})", nxt)
        state, _ = json.JSONDecoder().raw_decode(t, i + len(marker))
        path = url.replace(self.BASE, "")
        items = [it for it in (self.normalize(p, path) for p in state.get("products") or []) if it]
        return items, nxt

    def normalize(self, p, path):
        price = (p.get("price") or {}).get("price")
        if not price or not p.get("id"):
            return None
        orig = (p.get("price") or {}).get("originalPrice")
        brand = (p.get("brand") or "").strip()
        title = _strip_brand((p.get("title") or "").strip(), brand)
        type_ = classify(title, p.get("category"), path.split("/")[1].replace("-", " "), brands=(brand,),
                         lang="nl")
        gender = "men" if "heren" in path else None if path.startswith("/brands/") else "women"
        photo = (p.get("photo") or {}).get("url")
        return self.item(
            id=p["id"], title=title, brand=brand, type=type_, gender=gender, sizes=p.get("sizes") or [],
            price=price / 100, retail=orig / 100 if orig else None, photos=[photo] if photo else [],
            url=self.BASE + (p.get("url") or ""), details=p.get("category") or "")


# ---- Otrium ----------------------------------------------------------------------------------
class OtriumClient(_Shop):
    KEY, NAME, PREFIX, BASE = "otrium", "Otrium", "ot", "https://www.otrium.nl"
    CATEGORIES = ["dames/dames-kleding", "dames/dames-schoenen", "dames/dames-tassen",
                  "heren/heren-kleding", "heren/heren-schoenen", "heren/heren-tassen"]

    def start(self):
        return {"c": 0, "p": 1}

    def describe(self, cur):
        return f"{self.CATEGORIES[cur['c']].split('/')[1]} · page {cur['p']}"

    def fetch(self, cur):
        cat = self.CATEGORIES[cur["c"]]
        t = self._get(f"{self.BASE}/{cat}", params={"page": cur["p"]} if cur["p"] > 1 else None).text
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
        if not m:
            raise RuntimeError(f"Otrium page layout changed ({cat})")
        state = (json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("initialListingState") or {})
        prods = state.get("products") or []
        gender = "men" if cat.startswith("heren") else "women"
        hint = cat.split("/")[1].replace("-", " ")         # "dames tassen" -> bag when the title says nothing
        items = [it for it in (self.normalize(p, gender, hint) for p in prods) if it]
        if prods and cur["p"] < (state.get("totalPages") or 0):
            nxt = {"c": cur["c"], "p": cur["p"] + 1}
        elif cur["c"] + 1 < len(self.CATEGORIES):
            nxt = {"c": cur["c"] + 1, "p": 1}
        else:
            nxt = None
        return items, nxt

    def normalize(self, p, gender, hint=""):
        if (p.get("gate") or {}).get("level", "non_gated") != "non_gated" or not p.get("price"):
            return None       # members-only / private-sale items aren't buyable without an account
        brand = ((p.get("brand") or {}).get("name") or "").strip()
        name = (p.get("name") or "").strip()
        title = _strip_brand(name, brand)
        if title.isupper():
            title = title.capitalize()
        cats = p.get("translated_category_names") or []
        type_ = classify(title, hint, cats[2] if len(cats) > 2 else "", brands=(brand,), lang="nl")
        sizes = [s.split("-", 1)[1].upper() for s in p.get("available_sizes") or [] if s.startswith("int-")] or \
                [s.split("-", 1)[-1] for s in p.get("available_sizes") or []]
        photos = [i.get("url") for i in p.get("images") or [] if i.get("url")] or \
                 ([p["thumbnail"]] if p.get("thumbnail") else [])
        return self.item(
            id=p.get("id"), title=title, brand=brand, type=type_, gender=gender, sizes=sizes,
            price=_f(p.get("price")), retail=_f(p.get("regular_price")), photos=photos[:8],
            url=f"{self.BASE}/product/{p.get('slug')}", details=" > ".join(cats[:3]))


# ---- Vitkac ----------------------------------------------------------------------------------
class VitkacClient(_Shop):
    KEY, NAME, PREFIX, BASE = "vitkac", "Vitkac", "vk", "https://www.vitkac.com"
    MIN_DELAY = 2.5            # robots.txt: Crawl-delay 2 (2.5 s × 0.8 jitter = 2 s minimum)
    CATEGORIES = ["women/clothing-2", "women/shoes-1", "women/bags-2", "men/clothing-1", "men/shoes",
                  "men/bags-1"]
    FULL_CATALOG = False       # sale section only

    def start(self):
        return {"c": 0, "p": 1, "last": None}

    def describe(self, cur):
        return (f"sale {self.CATEGORIES[cur['c']].replace('-1', '').replace('-2', '')} · page {cur['p']}"
                + (f"/{cur['last']}" if cur.get("last") else ""))

    def fetch(self, cur):
        cat = self.CATEGORIES[cur["c"]]
        t = self._get(f"{self.BASE}/de/shop/sale/{cat}", params={"page": cur["p"]} if cur["p"] > 1 else None).text
        last = max([int(x) for x in re.findall(r"[?&]page=(\d+)", t)] + [1])
        gender = "men" if cat.startswith("men") else "women"
        blocks = re.split(r'<div class="product-media-query[^"]*" data-towarid="', t)[1:]
        items = [it for it in (self.normalize(b, gender) for b in blocks) if it]
        if blocks and cur["p"] < last:
            nxt = {"c": cur["c"], "p": cur["p"] + 1, "last": last}
        elif cur["c"] + 1 < len(self.CATEGORIES):
            nxt = {"c": cur["c"] + 1, "p": 1, "last": None}
        else:
            nxt = None
        return items, nxt

    @staticmethod
    def _eur(s):
        s = re.sub(r"[^\d,.]", "", s or "").replace(".", "").replace(",", ".")
        return _f(s)

    def normalize(self, b, gender):
        b = b[:6000]
        href = re.search(r'href="(/de/p/[^"]+)"', b)
        brand = re.search(r"<h4>\s*(.*?)\s*</h4>", b, re.S)
        if not href or not brand:
            return None
        brand = html.unescape(brand.group(1)).strip()
        if brand.isupper() and len(brand) > 4:
            brand = brand.title()
        alt = re.search(r'alt="([^"]*)"', b)
        title = html.unescape(alt.group(1)) if alt else ""
        title = re.split(r"\s+od\s+", title)[0].strip()                    # "Draped top od ENTIRE STUDIOS"
        label = re.search(r"<label[^>]*>(.*?)</label>", b, re.S)
        if not label:
            return None
        old = re.search(r"<span>([^<]*)</span>", label.group(1))
        now = re.sub(r"<span>[^<]*</span>|<small.*", "", label.group(1), flags=re.S)
        price, retail = self._eur(now), self._eur(old.group(1)) if old else None
        if not price:
            return None
        slug = href.group(1).rsplit("/", 1)[-1]
        pid = slug.rsplit("-", 1)[-1]
        slug_words = slug.rsplit("-", 1)[0].replace("-", " ")
        photos = re.findall(r'data-src="(https://img\.vitkac\.com/[^"]+)"', b)[:1] + \
                 re.findall(r'data-href="(https://img\.vitkac\.com/[^"]+)"', b)[:1]
        type_ = classify(title, slug_words.split()[-1], slug_words, brands=(brand,))
        return self.item(id=pid, title=title, brand=brand, type=type_, gender=gender, price=price,
                         retail=retail, photos=photos, url=self.BASE + href.group(1))


SHOPS = [BessetteClient, ItalistClient, MiintoClient, OtriumClient, VitkacClient]


if __name__ == "__main__":
    import sys
    import time
    cls = {c.KEY: c for c in SHOPS}[sys.argv[1]]
    c = cls()
    cur = c.start()
    for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 2):
        if cur is None:
            break
        print("--", c.describe(cur))
        items, cur = c.fetch(cur)
        print(len(items), "items")
        for it in items[:6]:
            print(" ", it["brand"], "|", it["title"][:40], "|", it["type"], it["gender"], "|", it["sizes"][:4],
                  it["price"], it["retail"], f"-{it['discount']}%")
        time.sleep(2.5)
