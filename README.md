# Resale Scraper

A local web app for clothing resellers. It searches resale marketplaces side by side, reads outlet
shops, and estimates which items could be resold at a profit. It runs on your own computer and
opens in your browser.

> [!WARNING]
> This is a personal, unofficial project, not affiliated with any site it reads. Some of these sites
> may prohibit automated access, and they can block your IP address or account. Profit figures are
> estimates, not advice. Read [Safe and responsible use](#safe-and-responsible-use) first.

## What it does

- **Search** Vinted and Vestiaire Collective together, with shared filters, price statistics,
  CSV/JSON export and a watch mode that notifies you about new listings.
- **Import** Grailed and Sellpy listings you're viewing, using a bookmark (no scraping).
- **Source** items from outlet shops: Sotto Sotto, Bessette, Italist, Miinto, Otrium and Vitkac.
- **Estimate** sale price, fees, shipping, risk and days to sell per platform, based on comparable
  listings.
- **Write listing texts** from templates, or optionally with Claude.
- **Save items and log sales**, so the estimates adjust to your own results.

The [detailed guide](vinted-scraper/README.md) explains each feature, the profit model and its limits.

## Setup

You need [Python 3](https://www.python.org/downloads/) (developed on 3.14, on Windows) and
[Git](https://git-scm.com/downloads). Without Git, use **Code → Download ZIP** on GitHub and open a
terminal in the extracted folder.

### Windows

```powershell
git clone https://github.com/Aleksandr-Sliamovic/resale-scraper.git
cd resale-scraper\vinted-scraper
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

If `python` isn't found, use `py` for the `venv` line.

### macOS / Linux (not tested)

```bash
git clone https://github.com/Aleksandr-Sliamovic/resale-scraper.git
cd resale-scraper/vinted-scraper
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Then open **http://127.0.0.1:5000**. Keep the terminal open while you use the app, and press
**Ctrl+C** in it to stop. Next time, only the last command is needed, from the `vinted-scraper` folder.

### Optional: listing texts written by Claude

Everything else works without this. It needs an [Anthropic API key](https://platform.claude.com/),
and each request is billed to your account. Set the key in the same terminal before starting the app:

```powershell
$env:ANTHROPIC_API_KEY = "your-key"
```

On macOS/Linux: `export ANTHROPIC_API_KEY="your-key"`.

## First steps

1. On the main page, pick the marketplaces, type a search and start with a few pages.
2. Open **Outlet sourcing** and then **Fees & settings**. Set your countries, shipping costs and
   platform fees: the defaults are partly guesses and may not match your country.
3. Scan one small shop first. Bessette takes about 4 requests; Otrium takes about an hour.
4. Filter the results, then click **Find comparables & profit**.
5. Check the comparable listings yourself before buying anything.

For Grailed and Sellpy, open http://127.0.0.1:5000/grailed and follow the bookmark instructions.

## Safe and responsible use

**The sites you read**

- Check each site's terms and the laws that apply to you. You are responsible for how you use this.
- Keep the default 2-second delay or raise it. At 1 second, Vinted started refusing requests after
  about 30 of them.
- Prefer small searches. Use deep scrape, full shop scans and watch mode sparingly, and don't run
  several at once: each job has its own delay, so the requests add up.
- If a site answers with HTTP 429 or 403, the app waits and slows down. If it stays blocked, stop and
  try much later. Please don't add proxies, CAPTCHA solving or other ways around a block.
- Requests come from your own IP address and use a Chrome-like network fingerprint.
- Don't republish the collected data or photos; they belong to the sites and sellers. Exports can
  contain content written by private people, so keep them to yourself.

**Your money**

- Prices, fees, risk and days to sell are estimates from limited data, and you can lose money.
  Vinted figures come from asking prices, not completed sales.
- Confirm price, stock, shipping, import costs, return rules and authenticity with the shop.
- Reselling can have tax and consumer-law consequences. Check the rules in your country.

**Your listings**

- Read every generated text before posting it. Templates state things such as "new with tags",
  "never worn" and "smoke-free home", which must be true for your item.
- Use your own photos, not the shop's.

**Your computer and data**

- The app has **no login**. It only listens on `127.0.0.1`, meaning your own computer. Don't change
  that address, forward the port or host it online.
- Scans, saved items, settings and the sales log are stored unencrypted in
  `vinted-scraper/data/resale.db`. Git ignores this file; don't share it. Copy it while the app is
  stopped to make a backup. It can grow to hundreds of megabytes.
- Never put API keys in the code or in a commit.
- **Write with Claude** sends the item's details and shop photo links to Anthropic. Nothing is sent
  there unless you click it.

## Troubleshooting

| Problem | Try |
|---|---|
| `python` isn't recognized | Use `py`, or reinstall Python with "Add to PATH" ticked |
| `No module named flask` | Run the `pip install` line again, and start the app with the `.venv` Python |
| The page doesn't open | Check that the terminal is still running and nothing else uses port 5000 |
| Rate limited, 429 or 403 | Stop, wait, then use a longer delay and fewer pages |
| A site suddenly returns nothing | Its page layout may have changed, so its client file needs an update |
| Few or no comparables | Normal for rare items; treat the estimate as unreliable |
| Changes to a template don't show | Restart the app |

## Project layout

```
vinted-scraper/
  app.py             web routes; start here
  jobs.py            background searches, delays and back-off
  scraper.py         Vinted
  vestiaire.py       Vestiaire Collective
  sottosotto.py      Sotto Sotto
  shops.py           the other outlet shops
  sourcing.py        shop scans and analysis
  pricing.py         profit model and default fees
  vocab.py           garment types and brand matching
  listing.py         listing texts
  store.py           local database
  templates/ static/ web pages and scripts
CLAUDE.md            architecture notes for developers and Claude Code
```

There are no automated tests. After a change, run the app and try the feature.

## License

No license has been chosen yet, so default copyright applies: you can read the code here, but no
general permission to reuse or redistribute it is given. The software comes without any warranty.
