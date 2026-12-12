import csv
import io
import json
import re
import time
from urllib.parse import quote

from flask import Flask, Response, abort, jsonify, render_template, request

import listing
import pricing
from jobs import JobStore
from scraper import DOMAINS, SORT_OPTIONS, STATUS_IDS, VintedClient
from shops import SHOPS
from sottosotto import SottoSottoClient
from sourcing import Sourcing
from store import Store
from vestiaire import REGIONS as VC_REGIONS, VestiaireClient

app = Flask(__name__)
clients = {"vinted": VintedClient(), "vestiaire": VestiaireClient()}
jobs = JobStore(clients)
store = Store()
sourcing = Sourcing(store, [SottoSottoClient()] + [cls() for cls in SHOPS], clients)
MAX_PAGES = max(c.MAX_PAGES for c in clients.values())

EXPORT_FIELDS = ["source", "id", "title", "brand", "size", "condition", "price",
                 "total_price", "original_price", "currency", "favourites", "url", "photo"]


def _num(v, default=None, cast=float):
    try:
        return cast(v) if v not in (None, "") else default
    except ValueError:
        return default


def _params(src):
    get_list = src.getlist if hasattr(src, "getlist") else (lambda k: src.get(k) or [])
    markets = [m for m in get_list("market") if m in clients] or ["vinted"]
    return {
        "markets": markets,
        "regions": {"vinted": src.get("country", "fr"),
                    "vestiaire": src.get("vc_region", "us")},
        "q": src.get("q", ""),
        "order": src.get("order", "newest_first"),
        "price_from": _num(src.get("price_from")),
        "price_to": _num(src.get("price_to")),
        "status": get_list("status"),
        "pages": max(1, min(_num(src.get("pages"), 1, int), MAX_PAGES)),
        "deep": str(src.get("deep", "")).lower() in ("1", "true", "on"),
        "delay": max(0.5, min(_num(src.get("delay"), 2), 10)),
        "max_items": _num(src.get("max_items"), 0, int),
    }


@app.route("/")
def index():
    return render_template("index.html", countries=sorted(DOMAINS), vc_regions=list(VC_REGIONS),
                           sorts=SORT_OPTIONS, statuses=STATUS_IDS)


@app.post("/api/jobs")
def start_job():
    job = jobs.start(_params(request.form))
    return jsonify({"id": job.id})


@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    job = jobs.get(job_id) or abort(404)
    return jsonify(job.snapshot(since=_num(request.args.get("since"), 0, int)))


@app.post("/api/jobs/<job_id>/stop")
def stop_job(job_id):
    job = jobs.get(job_id) or abort(404)
    job.stop()
    return jsonify({"ok": True})


@app.get("/api/jobs/<job_id>/export")
def export_job(job_id):
    job = jobs.get(job_id) or abort(404)
    items = list(job.items)
    name = f"listings-{job_id}"
    if request.args.get("format") == "json":
        return Response(json.dumps(items, ensure_ascii=False, indent=2),
                        mimetype="application/json",
                        headers={"Content-Disposition": f"attachment; filename={name}.json"})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(items)
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}.csv"})


SELLPY_URL = re.compile(r"^https://www\.sellpy\.(nl|se|de|fi|dk|fr|at|be|pl)/item/[A-Za-z0-9]+$")


def _clean_imported(raw):
    """Keep only expected fields from pasted bookmarklet data (Grailed or Sellpy), with sane
    types/URLs. The pasted data is untrusted."""
    def text(v, n=300):
        return str(v)[:n] if isinstance(v, (str, int, float)) and v != "" else None

    def num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    out = []
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("id", ""))
        url = str(it.get("url", ""))
        photo = str(it.get("photo") or "")
        if (iid.startswith("gr-") and iid[3:].isdigit()
                and url.startswith("https://www.grailed.com/listings/")):
            source, photo_ok = "grailed", photo.startswith("https://media-assets.grailed.com/")
        elif (iid.startswith("sp-") and iid[3:].isalnum() and SELLPY_URL.match(url)
              and url.endswith("/" + iid[3:])):
            source, photo_ok = "sellpy", photo.startswith("https://prod.images.sellpy.net/")
        else:
            continue
        out.append({
            "source": source, "id": iid, "title": text(it.get("title")),
            "brand": text(it.get("brand"), 100), "size": text(it.get("size"), 50),
            "condition": None, "price": num(it.get("price")),
            "original_price": num(it.get("original_price")), "total_price": None,
            "currency": text(it.get("currency"), 5), "favourites": 0, "url": url[:500],
            "photo": photo[:500] if photo_ok else None, "sold": it.get("sold") is True,
        })
    return out


@app.post("/api/import")
def import_listings():
    data = request.get_json(silent=True) or {}
    items = _clean_imported(data.get("items"))
    if not items:
        return jsonify({"error": "No valid Grailed or Sellpy listings in the pasted data."}), 400
    job, added = jobs.import_items(data.get("job_id"), items[0]["source"], items)
    new_items = job.items[-added:] if added else []
    return jsonify({"job_id": job.id, "received": len(items), "added": added, "items": new_items})


@app.get("/grailed")
def grailed_setup():
    with open(app.root_path + "/static/grailed_bookmarklet.js", encoding="utf-8") as f:
        code = f.read()
    return render_template("grailed.html", bookmarklet="javascript:" + quote(code, safe=""))


@app.get("/api/search")
def quick_search():
    """First page of newest listings from each selected marketplace (watch mode)."""
    p = _params(request.args)
    items, errors = [], []
    for i, market in enumerate(p["markets"]):
        if i:
            time.sleep(1)
        try:
            res = clients[market].search(
                region=p["regions"][market], query=p["q"], page=1, order="newest_first",
                price_from=p["price_from"], price_to=p["price_to"], status_ids=p["status"])
            items.extend(res["items"])
        except Exception as e:
            errors.append(f"{clients[market].NAME}: {e}")
    return jsonify({"items": items, "errors": errors, "fetched_at": int(time.time())})


# ---- sourcing (Sotto Sotto + other outlet shops) -----------------------------------------------
LIST_FIELDS = ["id", "title", "brand", "type", "category", "gender", "season", "year", "colors", "sizes",
               "price", "retail", "discount", "available", "url", "first_seen", "analyzed_at"]


def _summary(p, scans, saved=()):
    a = p.get("analysis") or {}
    out = {k: p.get(k) for k in LIST_FIELDS}
    out["source"] = pricing.source_of(p)
    out["shop"] = sourcing.shops[out["source"]].NAME if out["source"] in sourcing.shops else out["source"]
    out["photo"] = (p.get("photos") or [None])[0]
    # New = first seen in its shop's latest scan (on a shop's first scan, nothing is "new").
    m = scans.get(out["source"]) or {}
    out["is_new"] = bool(m.get("last") and p.get("first_seen") and p["first_seen"] >= m["last"]
                         and p["first_seen"] > (m.get("first") or 0))
    out["best"] = a.get("best")
    out["best_summary"] = a.get("best_summary")
    out["worth_it"] = a.get("worth_it")
    out["buy_cost"] = a.get("buy_cost")
    out["saved"] = p["id"] in saved
    out["platform_scores"] = {k: v.get("per_week") for k, v in (a.get("platforms") or {}).items()
                              if v.get("per_week") is not None}
    return out


@app.get("/sourcing")
def sourcing_page():
    return render_template("sourcing.html")


@app.get("/api/sourcing/items")
def sourcing_items():
    scans = {k: sourcing.scan_meta(k) for k in sourcing.shops}
    saved = store.saved_ids()
    items = [_summary(p, scans, saved) for p in store.products()]
    counts = {}
    for it in items:
        counts[it["source"]] = counts.get(it["source"], 0) + 1
    shops = [{"key": k, "name": c.NAME, "last_scan": scans[k]["last"], "items": counts.get(k, 0),
              "full": c.FULL_CATALOG, "url": getattr(c, "BASE", "https://www.sottosotto.it")}
             for k, c in sourcing.shops.items()]
    return jsonify({"items": items, "last_scan": max((m["last"] or 0 for m in scans.values()), default=0) or None,
                    "shops": shops, "pool": store.pool_counts(),
                    "task": sourcing.task.snapshot() if sourcing.task else None})


@app.get("/api/sourcing/items/<pid>")
def sourcing_item(pid):
    p = store.product(pid) or abort(404)
    saved = store.saved_one(pid)
    p["saved"] = saved is not None
    p["listings"] = _listings(p, saved)
    return jsonify(p)


def _listings(p, saved):
    """Template text per platform, replaced by what the user edited / Claude wrote for saved items.
    The price always follows the current analysis."""
    out = listing.all_listings(p, p.get("analysis"), sourcing.settings()["ships_from"])
    for plat, l in ((saved or {}).get("listings") or {}).items():
        if plat in out:
            out[plat] = dict(l, price=out[plat].get("price"))
    return out


@app.post("/api/sourcing/items/<pid>/listing")
def sourcing_listing(pid):
    p = store.product(pid) or abort(404)
    plat = (request.get_json(silent=True) or {}).get("platform")
    if plat not in pricing.PLATFORMS:
        abort(400)
    row = ((p.get("analysis") or {}).get("platforms") or {}).get(plat) or {}
    try:
        s = sourcing.settings()
        result = listing.ai_listing(p, plat, row.get("list_price"), s["listing_language"], s["ships_from"])
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 502
    # Saved items keep what Claude wrote.
    store.update_saved(pid, plat, {k: result[k] for k in ("title", "description", "tags", "source")})
    return jsonify(result)


@app.post("/api/sourcing/scan")
def sourcing_scan():
    try:
        keys = (request.get_json(silent=True) or {}).get("shops") or ["sottosotto"]
        return jsonify(sourcing.start_scan([str(k) for k in keys][:10]).snapshot())
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 409


@app.post("/api/sourcing/analyze")
def sourcing_analyze():
    ids = [str(i) for i in (request.get_json(silent=True) or {}).get("ids") or []][:50000]
    if not ids:
        return jsonify({"error": "Nothing selected to analyze."}), 400
    try:
        return jsonify(sourcing.start_analyze(ids).snapshot())
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 409


@app.get("/api/sourcing/task")
def sourcing_task():
    return jsonify(sourcing.task.snapshot() if sourcing.task else None)


@app.post("/api/sourcing/stop")
def sourcing_stop():
    sourcing.stop()
    return jsonify({"ok": True})


@app.post("/api/sourcing/recompute")
def sourcing_recompute():
    """Re-score analyzed items from cached comps (no requests)."""
    return jsonify({"recomputed": sourcing.recompute()})


@app.post("/api/sourcing/comps")
def sourcing_comps():
    """Grailed/Sellpy listings pasted from the bookmarklet, used as comparables."""
    items = _clean_imported((request.get_json(silent=True) or {}).get("items"))
    if not items:
        return jsonify({"error": "No valid Grailed or Sellpy listings in the pasted data."}), 400
    added = store.add_pool(items, time.time())
    n = sourcing.recompute()
    return jsonify({"received": len(items), "added": added, "source": items[0]["source"],
                    "sold": sum(i["sold"] for i in items), "recomputed": n,
                    "pool": store.pool_counts()})


@app.route("/api/sourcing/settings", methods=["GET", "POST"])
def sourcing_settings():
    if request.method == "POST":
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400)
        store.put_settings(pricing.merged_settings(data))
        sourcing.recompute()
    return jsonify({"settings": sourcing.settings(), "defaults": pricing.DEFAULT_SETTINGS,
                    "vinted_regions": sorted(DOMAINS), "vestiaire_regions": list(VC_REGIONS)})


# ---- saved items ------------------------------------------------------------------------------
@app.get("/saved")
def saved_page():
    return render_template("saved.html")


@app.get("/api/saved")
def saved_list():
    out = []
    for s in store.saved():
        p = store.product(s["product_id"])
        if not p:
            continue
        p["listings"] = _listings(p, s)
        src = pricing.source_of(p)
        p.update(saved_at=s["saved_at"], notes=s["notes"], edited=sorted(s["listings"]), source=src,
                 shop=sourcing.shops[src].NAME if src in sourcing.shops else src)
        out.append(p)
    return jsonify({"items": out, "min_profit": sourcing.settings()["min_profit"]})


@app.post("/api/saved")
def saved_add():
    pid = str((request.get_json(silent=True) or {}).get("id", ""))
    store.product(pid) or abort(404)
    store.save_item(pid, time.time())
    return jsonify({"ok": True, "saved": True})


@app.route("/api/saved/<pid>", methods=["PATCH", "DELETE"])
def saved_edit(pid):
    if request.method == "DELETE":
        store.unsave_item(pid)
        return jsonify({"ok": True, "saved": False})
    data = request.get_json(silent=True) or {}
    plat = data.get("platform")
    if plat is not None and plat not in pricing.PLATFORMS:
        abort(400)
    text = lambda k, n: str(data.get(k) or "")[:n]
    new = None
    if plat and not data.get("reset"):
        tags = data.get("tags") if isinstance(data.get("tags"), list) else []
        new = {"title": text("title", 200), "description": text("description", 8000),
               "tags": [str(t)[:60] for t in tags if str(t).strip()][:20],
               "source": "claude" if data.get("source") == "claude" else "edited"}
    notes = text("notes", 4000) if "notes" in data else None
    if not store.update_saved(pid, plat, new, notes):
        abort(404)
    p = store.product(pid)
    return jsonify({"ok": True, "listings": _listings(p, store.saved_one(pid)) if p else {}})


def _sale_record(data):
    rec = {}
    for f in ("product_id", "platform", "brand", "type", "title", "listed_at", "sold_at", "status", "notes"):
        if f in data:
            rec[f] = str(data[f])[:300] if data[f] not in (None, "") else None
    for f in ("buy_cost", "predicted_price", "predicted_days", "list_price", "sold_price"):
        if f in data:
            rec[f] = _num(data[f])
    if "status" in rec and rec["status"] not in ("listed", "sold", "returned", "unsold"):
        rec["status"] = "listed"
    if "platform" in rec and rec["platform"] not in pricing.PLATFORMS:
        rec["platform"] = None
    return rec


@app.route("/api/sales", methods=["GET", "POST"])
def sales():
    if request.method == "POST":
        rec = _sale_record(request.get_json(silent=True) or {})
        rec["status"] = rec.get("status") or "listed"
        sid = store.add_sale(rec)
        sourcing.recompute()
        return jsonify({"id": sid})
    return jsonify({"sales": store.sales(), "learned": sourcing.learned()})


@app.route("/api/sales/<int:sid>", methods=["PATCH", "DELETE"])
def sale(sid):
    if request.method == "DELETE":
        store.delete_sale(sid)
    else:
        store.update_sale(sid, _sale_record(request.get_json(silent=True) or {}))
    sourcing.recompute()
    return jsonify({"ok": True})


if __name__ == "__main__":
    print("Resale Scraper running at http://127.0.0.1:5000  (outlet sourcing: /sourcing)")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
