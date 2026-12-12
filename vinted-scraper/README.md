# Resale Scraper (Vinted + Vestiaire Collective)

Local web UI for searching Vinted and Vestiaire Collective listings side by side,
filtering them, watching for new ones and exporting to CSV/JSON — plus an **outlet sourcing** page
that finds items worth reselling on Sotto Sotto, Bessette, Italist, Miinto, Otrium and Vitkac (see below).

## Run

Needs Python 3 (developed on 3.14). All commands run from the `vinted-scraper` folder,
not the repository root.

**First time** (Windows, PowerShell or cmd):

```
cd vinted-scraper
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

If `python` isn't found, use `py` instead (the Windows Python launcher).

**Start the app** (every time, including all later runs — no need to recreate the venv or
reinstall; only re-run the `pip install` line if `requirements.txt` has changed):

```
cd vinted-scraper
.venv\Scripts\python app.py
```

It prints `Resale Scraper running at http://127.0.0.1:5000` — open that in your browser.
Keep the window open while you use the app; press **Ctrl+C** in it to stop. Restart it after
pulling changes (pages are cached while it runs).

On macOS/Linux use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`
and `.venv/bin/python app.py`.

Optional: **Write with Claude** on the sourcing page needs an Anthropic API key — set
`ANTHROPIC_API_KEY` before starting (PowerShell: `$env:ANTHROPIC_API_KEY = "sk-ant-..."`) or run
`ant auth login`. Everything else works without it.

Your data (sourcing scans, saved items, sales log, settings) is stored in `data/resale.db`
inside `vinted-scraper`; search results are kept in memory only and are gone after a restart.

## Features

- Pick one or both marketplaces: Vinted (FR, DE, UK, PL, ES, IT, US, ...) and
  Vestiaire Collective (US, UK, FR, DE, IT, ES)
- Shared filters: price range, condition, sort order, pages per marketplace
- Results grid with a source badge, photo, brand, size, condition and price
  (Vinted: incl. buyer fee; Vestiaire: original price when discounted)
- Instant text filter and re-sorting; avg / median price **per currency**
- Deep scrape past each site's per-search cap, run as a background job with live
  progress, per-marketplace counts, Stop and Max items
- **Watch mode**: re-checks the newest listings on every selected marketplace,
  highlights new ones and shows a desktop notification
- Export the current scrape (no re-scraping) to CSV or JSON, with a `source` column
- Colour theme picker in the top bar of every page: Auto (follows your system), Light or Dark;
  remembered in the browser

## Per-search caps and deep scrape

| Marketplace | Per page | Max pages | Max items per search |
|---|---|---|---|
| Vinted | 96 | 10 | 960 |
| Vestiaire | 60 | 17 | 1,020 |

Tick **Deep scrape** to go beyond that: the price range is split into bands, and every
band that still fills the last page is halved until it fits. If many listings share one
price, that band is split by condition. If one is still too big, the UI warns that some
items were missed. Bands run cheapest first, so a run stopped early or capped with
**Max items** leans toward low prices. Marketplaces run one after another.

## Request rate

Neither site publishes limits. Measured while building this:

| Site | Delay setting | Actual rate | Result |
|---|---|---|---|
| Vinted | 1 s | ~23–25 req/min | HTTP 429 after ~30 requests |
| Vinted | 2 s (default) | ~20 req/min | no 429s in testing |
| Vestiaire | 2 s (default) | ~25 req/min | no 429s over 53 requests |

On a 429/403 the job waits 30 s → 60 s → 120 s → 300 s, raises its own delay by 1.5×,
and stops if it's still blocked.

## How it works

- **Vinted** (`scraper.py`): fetches the public catalog page and parses item cards
  by their `data-testid` attributes.
- **Vestiaire** (`vestiaire.py`): sends the same JSON search request the Vestiaire
  search page sends (no account or key).
- Both use `curl_cffi` with a Chrome network fingerprint. `jobs.py` runs scrapes in the
  background. If a site changes its markup or request format, its client file is the
  place to update.

## Grailed (semi-manual, via bookmark)

Grailed can't be scraped automatically: its listings come from a search service that needs
a key Grailed issues only to its own web app, and automated browsers are stopped by a
Cloudflare bot check. Instead:

1. Open http://127.0.0.1:5000/grailed and drag **Send to Resale Scraper** to your bookmarks bar.
2. Browse Grailed normally, scroll until the listings you want have loaded, click the bookmark.
3. Switch to Resale Scraper and press Ctrl+V. The listings join the current results
   (duplicates skipped) and are included in exports.

The bookmark only reads listings already on your screen and makes no requests to Grailed.
Grailed cards don't show condition, so the Condition filter doesn't apply to them, and
Grailed isn't part of deep scrape or watch mode. If Grailed's page layout changes, update
`static/grailed_bookmarklet.js` and drag the bookmark to the bar again.

## Outlet sourcing (http://127.0.0.1:5000/sourcing)

Finds items on outlet shops worth buying to resell, estimates the profit on each platform, and writes
the listing.

1. **Scan selected shops**: tick the shops to read (the choice is remembered) and scan. Shops are read
   one after another at the usual ~2 s per request; **Stop** keeps what was read so far.

   | Shop | What is read | Size of a scan |
   |---|---|---|
   | [Sotto Sotto](https://www.sottosotto.it/en) | whole catalog, public Shopify feed | ~35 requests, 1–2 min |
   | [Bessette](https://shopbessette.com) | whole catalog, public Shopify feed; GBP prices converted at Shopify's own EUR rate | ~4 requests |
   | [Italist](https://www.italist.com) | women's + men's clothing, shoes, bags (Shopify collection feeds, max 25 000 per collection) | up to ~600 requests, ~25 min |
   | [Miinto](https://www.miinto.nl) | page 1 of each *sale* page in its sitemap (its robots.txt disallows `?page=`), so only part of the sale | ~830 requests, ~35 min |
   | [Otrium](https://www.otrium.nl) | women's + men's clothing, shoes, bags; members-only items are skipped | ~1 500 requests, ~1 h |
   | [Vitkac](https://www.vitkac.com) | women's + men's sale (clothing, shoes, bags), German store prices in EUR; its 2 s crawl delay is kept | ~400 requests, ~20 min |

   Giglio isn't supported: every request to it gets a bot-check page, and that isn't bypassed.
   If one Miinto page fails (a broken link in its sitemap, a server error), it's skipped with a warning
   and the scan goes on; being blocked (HTTP 429/403) still backs off and stops as before.

   Per item: brand, garment type (read from the title in English, Dutch, German or Italian, else the
   shop's category), gender, sizes in stock, price, retail price, discount, photos (Sotto Sotto also
   season and colours). Items first seen in a shop's latest scan are marked **NEW** (not on its first
   scan). After a complete scan of Sotto Sotto or Bessette, items that disappeared are marked out of
   stock; the other shops are only partly read, so a missing item there isn't marked sold out.
   Sotto Sotto tags all outerwear "coat"; the item's *MODELLO* line (giubbotto, bomber, piumino,
   smanicato…) refines it to jacket / down jacket / gilet so comps are searched for the right garment.
   Filter by **Shop** to see one shop's items.
2. Filter (brand, type, gender, shop, **size**, discount, max price, new only) and sort by profit, price
   (low→high or high→low), newest, oldest (by when a scan first saw the item) or discount. **Size** lists
   every size in stock across the shops, merged where shops write the same size differently ("M",
   "Medium", "IT48 | M"; "TU", "One Size"); tick several to see items in any of them. Numbered sizes stay
   per system (IT 40 ≠ FR 40). **Find comparables & profit** analyzes **all shown items** by default, or
   pick **First N** for a custom amount; above 300 items it asks first, with a time estimate. Per brand / garment type / gender it searches, once:
   - **Vestiaire, sold items** — real sale prices (weight 1×) and the search's sell-through rate;
   - **Vestiaire, for sale** (new condition) and **Vinted, for sale** (new with/without tags) — asking
     prices, weighted 0.5× and discounted to an expected sale price (Vinted has no public sold data).
   Results are cached (48 h by default), so items sharing a brand/type cost no extra requests.
   **Grailed and Sellpy** comps come from the bookmark (`/grailed`): copy a Grailed *Sold* page (marked
   sold) or a Sellpy search and press Ctrl+V on the sourcing page; analyzed items are re-scored at once.
3. For each platform the item gets: expected sale price (weighted median of same-brand, same-type comps,
   capped at 110% of retail), suggested list price, fees, your shipping, expected returns cost, profit,
   a **risk** deduction (when comps are few, assume nearer the 25th percentile), days to sell, and
   **€ per week** = risk-adjusted profit ÷ (days to sell + handling days). **Profit** sorting uses the best
   platform's risk-adjusted profit; items not analyzed yet come last.
   **Hide items that could lose money** (on by default) hides analyzed items whose best platform's
   risk-adjusted profit is below zero; the stats line says how many are hidden. Untick it to see them.
4. **Listing text** per platform in that platform's style (title, description, tags, price). The
   template works offline; **Write with Claude** uses the shop photos too (needs `ANTHROPIC_API_KEY` or
   `ant auth login`; one Claude Opus 5.5 request per click).
5. **Saved items** (`/saved`): click ☆ on a card (or **☆ Save** in its details) to keep an item. The
   Saved items page shows each one with photos, sizes, buy cost, profit per platform and the listing
   title / tags / description per platform (best platform first), with copy buttons and **Write with
   Claude**. Edits and Claude's text are stored per platform (also when edited in the sourcing
   dialog); **Reset to template** goes back. Prices always follow the latest analysis. Items
   that sold out in their shop or now could lose money get a warning.
6. **Sales log**: log an item when you list it, then mark it sold (price + date) or returned. The model
   learns per platform (and per brand after 2 outcomes) a price factor, a days factor and a return rate,
   shrunk toward "as predicted" until there's enough data, and re-scores everything.

### The model, and what to check

Everything is editable under **Fees & settings** (saved in `data/resale.db`). Set **Ships from** there to have
Grailed listing texts name your country; it's empty by default.

| | Default | Source |
|---|---|---|
| Shipping from each shop | Sotto Sotto €10, free over €100; Bessette €15, Italist €15, Miinto €5, Otrium €5.95, Vitkac €20 | Sotto Sotto's terms; the others are **rough guesses — check each shop's terms** |
| Extra costs % per shop | 0 | add import VAT/duties here if Bessette (UK) doesn't include them |
| Vinted | 0% seller fee; buyer pays protection + shipping | Vinted price list |
| Vestiaire | €12 flat under €75, else 15%, + 3% payment | fee pages differ by country — **verify yours** |
| Grailed | 9% (6% under ~€110) + 4.99% + €0.45 processing; you pay ~€15 shipping | Grailed help center (May 2026) |
| Sellpy | you get 40% of the first €50 + 70% above, −€1.20 per item | Sellpy help center |

Days-to-sell starts from a per-platform base (Vinted 21, Vestiaire 45, Grailed 30, Sellpy 30), scaled by
demand (Vestiaire sell-through, Vinted favourites), a brand prior (luxury → Vestiaire, streetwear →
Grailed, Grailed slower for womenswear) and your sales log. These bases are guesses until you log
sales — the log is what makes them yours.

An item is only marked **worth buying** with ≥ €15 risk-adjusted profit from at least 2 comps
(sold = 1, for sale = ½); fewer show "Thin data — check comps".

Limitations: "same season" can't be matched on resale sites (listings rarely state it), so comps are
same brand + garment type + gender + new condition. Vestiaire filters gender exactly; Vinted
can't, so men's searches add "heren"/"homme"… and titles naming the other gender are dropped — Vinted
men's comps can still include some womenswear. Brand matching keeps diffusion lines apart (Isabel Marant ≠
Isabel Marant Étoile, Max Mara ≠ Max Mara Weekend); when a listing has a brand field it must
name the same brand (Golden Craft ≠ Golden Goose), with old names as aliases (Maison Martin
Margiela = Maison Margiela). Comp searches use the language of the site (Vinted NL: "trui",
Vestiaire: English).

**Same garment type**: each comp's title is classified with the garment words in `vocab.py`
(EN/NL/FR/DE/IT plus common ES/PT, Dutch/German compounds like "kokerrok"). A word that names a
garment rules out other types, so a coat is never priced from "Wool jacket" or "jeans jas", a shirt
not from a T-shirt, a T-shirt not from a polo. Modifiers ("denim", "short", "polo", "with belt")
don't count against a match. A title naming no garment at all is dropped. Titles in other
languages or with typos can be dropped too, so a thin result means "check the comps".
