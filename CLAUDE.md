# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

The only project here is `vinted-scraper/`, a local Flask app ("Resale Scraper") that searches
Vinted and Vestiaire Collective, plus a bookmarklet-based import for Grailed and Sellpy, plus a
outlet sourcing page (`/sourcing`: Sotto Sotto, Bessette, Italist, Miinto, Otrium, Vitkac) that ranks
items by expected resale profit, and a
Saved items page (`/saved`) with their listing texts. `vinted-scraper/README.md`
is the detailed user-facing doc and the root `README.md` the GitHub front page (setup, safe use);
keep both in sync when behavior changes.

## Commands

Windows, Python venv at `vinted-scraper/.venv` (run from `vinted-scraper/`):

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py          # http://127.0.0.1:5000
```

In the desktop app, start it with the `vinted-scraper` config in `.claude/launch.json`.
There are no tests, linter or build step. Verify changes by running the app and driving the UI,
or by calling a client directly from a small script (write the script to a file rather than
`python -c` — PowerShell mangles inline quotes).

The server runs with `debug=False`, so **templates are cached: restart the server after editing
anything in `templates/`**.

## Architecture

- `app.py` — Flask routes. `clients = {"vinted": ..., "vestiaire": ...}` is the registry of
  marketplaces; `_params()` turns form/query args into the job param dict (markets, per-market
  regions, filters, pages, deep, delay clamped 0.5–10 s, max_items).
- `jobs.py` — `Job` runs a scrape on a daemon thread; `JobStore` keeps the last 20 jobs **in memory
  only**. The UI starts a job (`POST /api/jobs`) and polls `GET /api/jobs/<id>?since=N` for
  incremental items. Export (`/api/jobs/<id>/export`) reads the job's stored items, never re-scrapes.
- `scraper.py` (Vinted: parses server-rendered `/catalog` HTML by `data-testid`) and
  `vestiaire.py` (Vinted-compatible wrapper around Vestiaire's JSON search POST) — one client class each.
- `static/theme.js` — loaded in every page's `<head>`; sets `<html data-theme=light|dark>` from the
  Auto/Light/Dark picker (`<select data-theme-pick>`, localStorage `theme`). Dark colours go under
  `:root[data-theme=dark]`, not `prefers-color-scheme`.
- `templates/index.html` — the search UI (vanilla JS): filtering, sorting, per-currency stats,
  watch mode (`/api/search`, page 1 newest of each market), Grailed paste import.

### Outlet sourcing

- `sottosotto.py` — reads the shop's public Shopify feed `/products.json?limit=250&page=N` and
  normalizes products (`ss-<id>`; type/season/gender/colour come from Shopify tags like
  `subcategory_coat`, `stagione_autunno_inverno`, `gender_donna`). Don't use `sort_by` collection URLs
  (disallowed in its robots.txt).
- `shops.py` — the other shops, with the same paging interface as `SottoSottoClient` (`KEY`, `PREFIX` = id
  prefix, `FULL_CATALOG`, `MIN_DELAY`, `start()`, `fetch(cursor) -> (items, next_cursor)`, `describe()`).
  A new shop goes in `SHOPS`, `SCAN_COST` in `sourcing.html` and `pricing.DEFAULT_SETTINGS["shops"]`.
  Each reads only what its robots.txt allows (the docstring says what and why). Giglio is left out
  because every request gets an Akamai bot check. A product's `source` picks its shop's shipping
  settings (`pricing.source_of()`; old rows without one are Sotto Sotto). Only `FULL_CATALOG` shops mark
  unseen items sold out. Scan state per shop is `meta("scan:<key>")` = {first, last}.
  `fetch()` may raise `shops.SkipPage(msg, next_cursor)` for one bad page; `sourcing._scan` warns and
  continues (Miinto does this; its sitemap has slugs with spaces, fixed to hyphens).
- `vocab.py` — garment types: Italian source words → search word per language. `GARMENT_WORDS` maps
  title words/phrases to type(s): *strong* words rule out other types (comp must be the same garment —
  user requirement: a jacket is never a comp for a coat), *weak* ones are modifiers ("denim", "polo",
  "belt"); phrases are consumed first ("t shirt", "jeans jas"), NL/DE compounds match by ending.
  `refine_type()` turns Sotto Sotto's catch-all "coat" into jacket/down jacket/gilet from the
  `MODELLO:` line; `classify()` types the other shops' titles (`lang="nl"` makes "vest" a cardigan).
  `brand_matches()` keeps diffusion lines apart; with a listing's brand field
  (`is_brand_field=True`) names must contain each other (Golden Craft ≠ Golden Goose), `BRAND_ALIASES`
  for old names. After changing vocab, `POST /api/sourcing/recompute` re-scores from cache.
- `store.py` — SQLite `data/resale.db` (git-ignored): products + analysis, comps cache
  (key = brand|type|gender, per search), bookmarklet comps pool, sales log, settings, `saved` items
  (only user-edited / Claude-written listing text per platform; templates fill the rest at read time).
- `templates/saved.html` (`/saved`, `/api/saved`) — "favourites": saved items with per-platform listing
  text, autosaved edits. The sourcing page hides items whose best risk-adjusted profit is < 0
  ("Hide items that could lose money", on by default).
- `sourcing.py` — one background task at a time (scan / analyze), same delay+backoff as jobs.py;
  `recompute()` re-scores from cache with no requests (after settings, pastes, sales-log edits).
- `pricing.py` — pure profit model: `DEFAULT_SETTINGS` (fees per platform), `analyze()`,
  `learning()` (shrunk price/days factors + return rate from the sales log).
- `listing.py` — per-platform template listing; `ai_listing()` calls Claude (`claude-opus-5-5`,
  structured output, server-side fallbacks) only when the user clicks "Write with Claude".
- Vestiaire `search(..., sold=True)` returns sold items; Vinted has no public sold data.

### Client contract (what `jobs.py` relies on)

Every client exposes `NAME`, `PAGE_SIZE`, `MAX_PAGES`, `MIN_BAND_WIDTH`, `INITIAL_CUTS` and
`search(region, query, page, order, price_from, price_to, status_ids) -> {"items": [...]}`, and
raises `scraper.RateLimited` on 429/403. Shared vocabulary is Vinted's: `order` uses
`SORT_OPTIONS` keys and `status_ids` uses `STATUS_IDS` ("6","1","2","3","4"); other clients map
these to their own values. Items are flat dicts with the fields in `app.EXPORT_FIELDS`; `id` must be
unique across markets (Vinted int, Vestiaire `vc-<id>`, Grailed `gr-<id>`) because jobs dedupe by id.

Adding a marketplace means: a client class, an entry in `clients`, its region in `_params()`,
a checkbox/region select in `index.html`, and a `.src.<name>` badge style.

### Deep scrape (`Job._run_deep`)

Each site caps a single search (Vinted 10×96, Vestiaire 17×60). Deep mode splits the price range at
the client's `INITIAL_CUTS`, probes each band's last reachable page, halves bands whose last page is
full (down to `MIN_BAND_WIDTH`), then splits by condition, and only then warns that items were
missed. Max items is enforced inside `_add`. Markets run sequentially.

### Rate limiting

`Job._fetch` sleeps `delay × U(0.8, 1.3)` between requests; on `RateLimited` it backs off
30/60/120/300 s and multiplies the job's delay by 1.5 (cap 10 s). Measured: Vinted 429s at 1 s delay
(~25 req/min) but not at the 2 s default; Vestiaire fine at 2 s. Don't lower the 2 s default.

### Grailed / Sellpy

Not scraped server-side (Sellpy's search runs on a key issued to its own web app — same rule as Grailed). `static/grailed_bookmarklet.js` runs in the user's own browser on a Grailed
page, (or a Sellpy page: `article[data-item-id]` tiles) reads loaded listing cards (Grailed `/sold/...` pages → `sold: true`) and copies `{"resaleScraper":1,"items":[...]}` to the clipboard;
pasting in the search UI POSTs it to `/api/import`, on the sourcing page to `/api/sourcing/comps`;
`_clean_imported()` whitelists fields and validates id/url/photo prefixes (the pasted data is untrusted). Imports attach to the current job or
create a non-running holder job. `/grailed` serves the setup page with the bookmarklet URL-encoded
from the JS file, so edits to the JS take effect on reload (users must re-drag the bookmark).

## Project constraints

- The user's IP is the only one used: no proxy rotation, CAPTCHA/Cloudflare/bot-check bypass, or
  block evasion. Grailed's API key (issued to its own web app) must not be harvested; headless
  browsers were tried and hit Cloudflare, so stay with the bookmarklet approach.
- The user declined (for now) a shared cross-job rate limiter, daily request cap, stop-on-first-403
  and a 60 s minimum watch interval; don't add them unless asked.
