"""Vinted catalog scraper.

Vinted renders its catalog server-side, so we fetch the public catalog page
(the same URL you see in your browser) and parse the item cards out of the HTML.
curl_cffi impersonates Chrome's TLS fingerprint so the request isn't flagged as a bot.
"""
import re
import time
import threading
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from curl_cffi import requests

DOMAINS = {
    "fr": "www.vinted.fr", "de": "www.vinted.de", "uk": "www.vinted.co.uk",
    "pl": "www.vinted.pl", "es": "www.vinted.es", "it": "www.vinted.it",
    "nl": "www.vinted.nl", "be": "www.vinted.be", "lt": "www.vinted.lt",
    "cz": "www.vinted.cz", "at": "www.vinted.at", "pt": "www.vinted.pt",
    "se": "www.vinted.se", "fi": "www.vinted.fi", "dk": "www.vinted.dk",
    "us": "www.vinted.com",
}

SORT_OPTIONS = ["relevance", "newest_first", "price_low_to_high", "price_high_to_low"]

# Vinted's condition filter ids
STATUS_IDS = {
    "6": "New with tags", "1": "New without tags", "2": "Very good",
    "3": "Good", "4": "Satisfactory",
}

PAGE_SIZE = 96
MAX_CATALOG_PAGES = 10  # Vinted returns nothing past page 10 for any search


class RateLimited(RuntimeError):
    pass


_ID_RE = re.compile(r"^product-item-id-(\d+)$")
_NUM_RE = re.compile(r"[\d\s.,  ]+")


def parse_price(text):
    """'1 234,50 €' / '£12.00' / '12.00 €' -> (1234.5, '€')."""
    if not text:
        return None, None
    text = text.replace(" ", " ").replace(" ", " ").strip()
    m = _NUM_RE.search(text)
    if not m:
        return None, text
    raw = m.group(0).strip().replace(" ", "")
    currency = (text[:m.start()] + text[m.end():]).strip() or None
    if "," in raw and "." in raw:  # 1.234,50 or 1,234.50
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")
    try:
        return float(raw), currency
    except ValueError:
        return None, currency


class VintedClient:
    NAME = "Vinted"
    PAGE_SIZE = PAGE_SIZE
    MAX_PAGES = MAX_CATALOG_PAGES
    MIN_BAND_WIDTH = 0.5
    INITIAL_CUTS = [3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100, 150, 200, 300, 500, 1000]
    SESSION_TTL = 30 * 60

    def __init__(self):
        self._sessions = {}
        self._lock = threading.Lock()

    def _session(self, domain, force=False):
        with self._lock:
            cached = self._sessions.get(domain)
            if cached and not force and time.time() - cached[1] < self.SESSION_TTL:
                return cached[0]
            s = requests.Session(impersonate="chrome")
            s.get(f"https://{domain}/", timeout=20)  # pick up session cookies
            self._sessions[domain] = (s, time.time())
            return s

    def search(self, region="fr", query="", page=1, order="newest_first",
               price_from=None, price_to=None, status_ids=None, brand_ids=None):
        domain = DOMAINS.get(region, DOMAINS["fr"])
        params = [("search_text", query or ""), ("page", int(page)),
                  ("order", order if order in SORT_OPTIONS else "newest_first")]
        if price_from not in (None, ""):
            params.append(("price_from", price_from))
        if price_to not in (None, ""):
            params.append(("price_to", price_to))
        for sid in status_ids or []:
            params.append(("status_ids[]", sid))
        for bid in brand_ids or []:
            params.append(("brand_ids[]", bid))

        url = f"https://{domain}/catalog"
        last_status = None
        for attempt in range(2):
            s = self._session(domain, force=attempt > 0)
            r = s.get(url, params=params, timeout=25)
            last_status = r.status_code
            if r.status_code == 200:
                items = self.parse_catalog(r.text, domain)
                return {"items": items, "page": int(page), "url": r.url}
            if r.status_code == 429:
                raise RateLimited("Vinted returned HTTP 429 (too many requests)")
        if last_status == 403:
            raise RateLimited("Vinted returned HTTP 403 (blocked)")
        raise RuntimeError(f"Vinted returned HTTP {last_status}")

    @staticmethod
    def parse_catalog(html, domain):
        soup = BeautifulSoup(html, "html.parser")
        items, seen = [], set()
        for box in soup.find_all(attrs={"data-testid": _ID_RE}):
            item_id = _ID_RE.match(box["data-testid"]).group(1)
            if item_id in seen:
                continue
            seen.add(item_id)
            pre = f"product-item-id-{item_id}"

            def text(suffix):
                el = box.find(attrs={"data-testid": pre + suffix})
                return el.get_text(" ", strip=True) if el else None

            link = box.find("a", attrs={"data-testid": pre + "--overlay-link"})
            img = box.find("img", attrs={"data-testid": pre + "--image--img"})
            fav = box.find(attrs={"data-testid": "favourite-count-text"})
            total_el = box.find(attrs={"data-testid": "total-combined-price"})
            alt = (link.get("title") if link else None) or (img.get("alt") if img else "") or ""

            subtitle = text("--description-subtitle") or ""
            parts = [p.strip() for p in subtitle.split("·")]
            size = parts[0] if len(parts) > 1 else None
            condition = parts[-1] if parts and parts[-1] else None

            price, currency = parse_price(text("--price-text"))
            total, _ = parse_price(total_el.get_text(strip=True) if total_el else None)
            href = link.get("href") if link else f"/items/{item_id}"

            items.append({
                "source": "vinted",
                "id": int(item_id),
                # alt looks like "Title, Brand: X, Condition: Y, ..." (localized labels)
                "title": re.split(r", [^,:]{2,25}: ", alt)[0].strip() if alt else None,
                "brand": text("--description-title"),
                "size": size,
                "condition": condition,
                "price": price,
                "total_price": total,
                "currency": currency,
                "favourites": int(fav.get_text(strip=True)) if fav and fav.get_text(strip=True).isdigit() else 0,
                "photo": img.get("src") if img else None,
                "url": urljoin(f"https://{domain}", href.split("?")[0]),
                "description": alt,
            })
        return items


if __name__ == "__main__":
    c = VintedClient()
    res = c.search("fr", "nike")
    print(len(res["items"]), "items from", res["url"])
    for it in res["items"][:5]:
        print(it)
