"""Profit model: comparables -> expected sale price, fees, days to sell, risk-adjusted profit
and a ranking score (profit per week the money is tied up). Pure functions, no network.

Every number the model uses comes from `settings` (editable in the UI) or from the
user's own sales log (`learning()`), so it can be checked and corrected.
"""
import copy
import math
from datetime import date, datetime

from vocab import brand_matches, fold, title_matches_type, title_other_gender

DEFAULT_SETTINGS = {
    # Shipping to you per order, free over an order value (0 = never free), and extra costs as % of
    # the price (import VAT/duties for shops outside the EU). Rough defaults: check them per shop.
    "shops": {
        "sottosotto": {"label": "Sotto Sotto", "inbound_shipping": 10.0, "free_shipping_over": 100.0, "extra_pct": 0},
        "bessette": {"label": "Bessette", "inbound_shipping": 15.0, "free_shipping_over": 0, "extra_pct": 0},
        "italist": {"label": "Italist", "inbound_shipping": 15.0, "free_shipping_over": 0, "extra_pct": 0},
        "miinto": {"label": "Miinto", "inbound_shipping": 5.0, "free_shipping_over": 0, "extra_pct": 0},
        "otrium": {"label": "Otrium", "inbound_shipping": 5.95, "free_shipping_over": 0, "extra_pct": 0},
        "vitkac": {"label": "Vitkac", "inbound_shipping": 20.0, "free_shipping_over": 0, "extra_pct": 0},
    },
    "handling_days": 5,            # delivery from the shop + photographing/listing
    "min_profit": 15.0,            # "worth buying" needs at least this risk-adjusted profit...
    "min_evidence": 2.0,           # ...from at least this many comps (sold = 1, for sale = 0.5)
    "fx": {"EUR": 1.0, "USD": 0.92, "GBP": 1.17, "PLN": 0.23, "SEK": 0.087, "DKK": 0.134, "CZK": 0.04},
    "vinted_region": "nl",
    "vestiaire_region": "nl",
    "listing_language": "English",
    "ships_from": "",              # country named in Grailed listing texts; empty = not mentioned
    "comps_max_age_hours": 48,
    "platforms": {
        "vinted": {"label": "Vinted", "enabled": True, "fee_pct": 0, "low_threshold": 0, "low_pct": 0,
                   "low_flat": 0, "min_fee": 0, "payment_pct": 0, "payment_fixed": 0, "listing_fee": 0,
                   "outbound_shipping": 0, "return_rate": 0.03, "return_cost": 6, "relist_markdown": 0.05,
                   "base_days": 21, "active_discount": 0.85, "list_markup": 0.10},
        "vestiaire": {"label": "Vestiaire", "enabled": True, "fee_pct": 15, "low_threshold": 75, "low_pct": 0,
                      "low_flat": 12, "min_fee": 0, "payment_pct": 3, "payment_fixed": 0, "listing_fee": 0,
                      "outbound_shipping": 0, "return_rate": 0.08, "return_cost": 0, "relist_markdown": 0.10,
                      "base_days": 45, "active_discount": 0.85, "list_markup": 0.05},
        "grailed": {"label": "Grailed", "enabled": True, "fee_pct": 9, "low_threshold": 110, "low_pct": 6,
                    "low_flat": 0, "min_fee": 1.85, "payment_pct": 4.99, "payment_fixed": 0.45, "listing_fee": 0,
                    "outbound_shipping": 15, "return_rate": 0.04, "return_cost": 15, "relist_markdown": 0.05,
                    "base_days": 30, "active_discount": 0.85, "list_markup": 0.12},
        "sellpy": {"label": "Sellpy", "enabled": True, "model": "sellpy", "share_low": 40, "share_high": 70,
                   "split_at": 50, "listing_fee": 1.2, "outbound_shipping": 0, "return_rate": 0,
                   "return_cost": 0, "relist_markdown": 0, "base_days": 30, "active_discount": 0.9,
                   "list_markup": 0},
    },
}
PLATFORMS = list(DEFAULT_SETTINGS["platforms"])
SHOP_FIELDS = ("inbound_shipping", "free_shipping_over", "extra_pct")

# Rough brand tiers, used only as a prior for which platform sells faster when data is thin.
LUXURY = {fold(b) for b in [
    "Balenciaga", "Gucci", "Prada", "Saint Laurent", "Chloé", "Dolce & Gabbana", "Valentino", "Bottega Veneta",
    "Loewe", "Celine", "Fendi", "Givenchy", "Burberry", "Alexander McQueen", "Miu Miu", "Versace",
    "Brunello Cucinelli", "Max Mara", "Jil Sander", "The Row", "Alaïa", "Tom Ford", "Moncler", "Khaite",
    "Alessandra Rich", "Isabel Marant", "Loro Piana", "Etro", "Missoni", "Moschino", "Ermanno Scervino",
    "Fabiana Filippi", "Alexandre Vauthier", "Self-Portrait", "Zimmermann", "Ganni", "Marni", "Lanvin",
    "Maison Margiela", "Mm6 Maison Margiela", "Sportmax", "Golden Goose", "Philosophy Di Lorenzo Serafini",
    "Ermanno Firenze", "Pinko", "Twinset", "Elisabetta Franchi", "Patou", "Courrèges", "Off-White"]}
STREETWEAR = {fold(b) for b in [
    "Palm Angels", "Off-White", "Stone Island", "Carhartt", "Carhartt Wip", "Stüssy", "Supreme", "Bape",
    "A Bathing Ape", "Dickies", "Nike", "Adidas", "New Balance", "Represent", "Fear Of God", "Essentials",
    "Rick Owens", "C.P. Company", "Cp Company", "Heron Preston", "Vetements", "Our Legacy", "Acne Studios",
    "Ami Paris", "Kenzo", "Diesel", "Dsquared2", "Gcds", "Barrow", "Msgm", "Moncler Grenoble", "Arc'Teryx",
    "Salomon", "Comme Des Garçons", "Jacquemus", "Axel Arigato", "Autry", "Philippe Model", "Peuterey",
    "Bomboogie", "Aspesi", "Woolrich", "Napapijri", "The North Face", "Puma", "Champion", "Bacon"]}


def merged_settings(saved):
    s = copy.deepcopy(DEFAULT_SETTINGS)
    for k, v in (saved or {}).items():
        if k == "platforms" and isinstance(v, dict):
            for p, cfg in v.items():
                if p in s["platforms"] and isinstance(cfg, dict):
                    s["platforms"][p].update(cfg)
        elif k == "fx" and isinstance(v, dict):
            s["fx"].update(v)
        elif k == "shops" and isinstance(v, dict):
            for shop, cfg in v.items():
                if shop in s["shops"] and isinstance(cfg, dict):
                    s["shops"][shop].update({f: cfg[f] for f in SHOP_FIELDS if isinstance(cfg.get(f), (int, float))})
        elif k in ("inbound_shipping", "free_shipping_over") and isinstance(v, (int, float))                 and "sottosotto" not in ((saved or {}).get("shops") or {}):
            s["shops"]["sottosotto"][k] = v     # settings saved before there were several shops
        elif k in s:
            s[k] = v
    return s


CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "US$": "USD", "£": "GBP", "zł": "PLN", "kr": "SEK", "Kč": "CZK"}


def to_eur(price, currency, settings):
    if price is None:
        return None
    cur = CURRENCY_SYMBOLS.get((currency or "").strip(), (currency or "EUR").strip().upper())
    rate = settings["fx"].get(cur)
    return round(price * rate, 2) if rate else None


def platform_fees(price, cfg):
    """Everything the platform keeps from a sale at `price` (EUR)."""
    if cfg.get("model") == "sellpy":
        split = cfg.get("split_at", 50)
        payout = (cfg.get("share_low", 40) / 100 * min(price, split)
                  + cfg.get("share_high", 70) / 100 * max(price - split, 0))
        return price - payout + cfg.get("listing_fee", 0)
    if price < cfg.get("low_threshold", 0):
        commission = cfg.get("low_flat") or price * cfg.get("low_pct", 0) / 100
    else:
        commission = price * cfg.get("fee_pct", 0) / 100
    commission = max(commission, cfg.get("min_fee", 0))
    payment = price * cfg.get("payment_pct", 0) / 100 + cfg.get("payment_fixed", 0)
    return commission + payment + cfg.get("listing_fee", 0)


def source_of(product):
    """Which shop a product is from (products scanned before there were several shops are Sotto Sotto)."""
    return product.get("source") or "sottosotto"


def buy_cost(product, settings):
    price = product.get("price") or 0
    shop = settings["shops"].get(source_of(product)) or settings["shops"]["sottosotto"]
    free_over = shop.get("free_shipping_over") or 0
    ship = 0 if free_over and price >= free_over else shop.get("inbound_shipping") or 0
    ship += price * (shop.get("extra_pct") or 0) / 100
    return round(price + ship, 2), round(ship, 2)


# ---- comparables ----------------------------------------------------------------------
def relevant_comps(product, raw, settings, platform, sold, weight, discount):
    """Turn raw listings into weighted EUR comps, keeping only same brand + same garment type."""
    out = []
    for it in raw or []:
        if it.get("id") == product["id"]:
            continue
        title = " ".join(x for x in (it.get("title"), it.get("description")) if x)
        if it.get("brand"):
            if not brand_matches(product["brand"], it["brand"], is_brand_field=True):
                continue
        elif not brand_matches(product["brand"], it.get("title") or ""):
            continue
        if product.get("type") and not title_matches_type(
                it.get("title") or "", product["type"], brands=(product["brand"], it.get("brand") or ""),
                description=it.get("description")):
            continue
        if title_other_gender(title, product.get("gender")):
            continue
        eur = to_eur(it.get("price"), it.get("currency"), settings)
        if not eur or eur <= 0:
            continue
        out.append({"platform": platform, "sold": sold, "weight": weight,
                    "price": eur, "adj_price": round(eur * discount, 2),
                    "title": it.get("title"), "brand": it.get("brand"), "size": it.get("size"),
                    "condition": it.get("condition"), "url": it.get("url"), "photo": it.get("photo"),
                    "favourites": it.get("favourites") or 0})
    return out


def _wquantile(pairs, q):
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    acc = 0
    for v, w in pairs:
        acc += w
        if acc >= q * total:
            return v
    return pairs[-1][0]


def comp_stats(comps):
    if not comps:
        return None
    med = _wquantile([(c["adj_price"], c["weight"]) for c in comps], 0.5)
    comps = [c for c in comps if 0.25 * med <= c["adj_price"] <= 4 * med]  # drop outliers
    pairs = [(c["adj_price"], c["weight"]) for c in comps]
    return {"median": round(_wquantile(pairs, 0.5), 2), "p25": round(_wquantile(pairs, 0.25), 2),
            "p75": round(_wquantile(pairs, 0.75), 2), "n_sold": sum(c["sold"] for c in comps),
            "n_active": sum(not c["sold"] for c in comps), "n_eff": round(sum(w for _, w in pairs), 2),
            "median_favs": sorted(c["favourites"] for c in comps)[len(comps) // 2]}


def gather_comps(product, raw, pool, settings):
    """raw: {"vinted": {...}, "vestiaire": {...}, "vestiaire_sold": {...}} from searches;
    pool: listings pasted via the bookmarklet (Grailed / Sellpy, sold or active)."""
    P = settings["platforms"]
    comps = {
        "vinted": relevant_comps(product, (raw.get("vinted") or {}).get("items"), settings, "vinted",
                                 False, 0.5, P["vinted"]["active_discount"]),
        "vestiaire": (relevant_comps(product, (raw.get("vestiaire_sold") or {}).get("items"), settings,
                                     "vestiaire", True, 1.0, 1.0)
                      + relevant_comps(product, (raw.get("vestiaire") or {}).get("items"), settings,
                                       "vestiaire", False, 0.5, P["vestiaire"]["active_discount"])),
    }
    for plat in ("grailed", "sellpy"):
        sold = [i for i in pool if i["source"] == plat and i.get("sold")]
        active = [i for i in pool if i["source"] == plat and not i.get("sold")]
        comps[plat] = (relevant_comps(product, sold, settings, plat, True, 1.0, 1.0)
                       + relevant_comps(product, active, settings, plat, False,
                                        0.7 if plat == "sellpy" else 0.5, P[plat]["active_discount"]))
    return comps


# ---- learning from the sales log ----------------------------------------------------------
def _days_between(a, b):
    try:
        return (datetime.fromisoformat(b[:10]) - datetime.fromisoformat(a[:10])).days
    except (TypeError, ValueError):
        return None


def learning(sales):
    """Correction factors from logged outcomes, shrunk toward 1 until there's enough data.

    price factor  = geometric mean of sold_price / predicted_price
    days factor   = geometric mean of actual_days / predicted_days (unsold listings older
                    than predicted count as a lower bound)
    return rate   = returns / (sold + returns), shrunk toward the platform default
    Keys: platform, and "platform|brand" once a brand has 2+ outcomes.
    """
    groups = {}
    today = date.today().isoformat()
    for s in sales:
        plat = s.get("platform")
        if not plat:
            continue
        for key in (plat, f"{plat}|{fold(s.get('brand'))}"):
            g = groups.setdefault(key, {"p": [], "d": [], "sold": 0, "returned": 0})
            status = s.get("status")
            if status == "sold":
                g["sold"] += 1
                if s.get("sold_price") and s.get("predicted_price"):
                    g["p"].append(math.log(s["sold_price"] / s["predicted_price"]))
                days = _days_between(s.get("listed_at"), s.get("sold_at"))
                if days is not None and s.get("predicted_days"):
                    g["d"].append(math.log(max(days, 1) / s["predicted_days"]))
            elif status == "returned":
                g["returned"] += 1
            elif status == "listed" and s.get("predicted_days"):
                days = _days_between(s.get("listed_at"), today)
                if days and days > s["predicted_days"]:
                    g["d"].append(math.log(days / s["predicted_days"]))
    out = {}
    for key, g in groups.items():
        np_, nd = len(g["p"]), len(g["d"])
        if "|" in key and max(np_, nd, g["sold"] + g["returned"]) < 2:
            continue
        out[key] = {
            "price": round(math.exp(sum(g["p"]) / (np_ + 3)), 3),   # shrink: k=3 pseudo-obs at ratio 1
            "days": round(math.exp(sum(g["d"]) / (nd + 3)), 3),
            "n_price": np_, "n_days": nd, "sold": g["sold"], "returned": g["returned"],
        }
    return out


def _factor(learned, platform, brand, field):
    f = learned.get(platform, {}).get(field, 1.0)
    return f * learned.get(f"{platform}|{fold(brand)}", {}).get(field, 1.0)


def _return_rate(learned, platform, prior):
    g = learned.get(platform)
    if not g:
        return prior
    n = g["sold"] + g["returned"]
    return (g["returned"] + 10 * prior) / (n + 10)


# ---- the estimate -------------------------------------------------------------------------
def nice_price(p):
    if p >= 100:
        return float(round(p / 5) * 5)
    return float(round(p))


def demand_factor(platform, stats, raw):
    """>1 = slower than the platform's base, <1 = faster."""
    if platform == "vestiaire":
        sold_total = (raw.get("vestiaire_sold") or {}).get("total")
        active_total = (raw.get("vestiaire") or {}).get("total")
        if sold_total is not None and active_total:
            st = sold_total / (sold_total + active_total)   # share of this search that has sold
            return min(max((0.35 / max(st, 0.05)) ** 0.5, 0.5), 2.5), f"sell-through {st:.0%}"
    if platform == "vinted" and stats:
        favs = stats["median_favs"]
        return min(max(1.5 / (1 + favs / 10), 0.5), 1.5), f"median {favs} favourites"
    return 1.0, None


def tier_factor(platform, product):
    b = fold(product.get("brand"))
    f = 1.0
    if b in STREETWEAR:
        f *= {"grailed": 0.8, "vestiaire": 1.15}.get(platform, 1.0)
    elif b in LUXURY:
        f *= {"vestiaire": 0.8, "grailed": 1.2, "sellpy": 1.15}.get(platform, 1.0)
    if platform == "grailed" and product.get("gender") == "women":
        f *= 1.4   # Grailed's audience is mostly menswear
    return f


def rank_key(row):
    """Profitable options rank by € per week; losing ones by the smallest loss (dividing a loss by
    fewer weeks would otherwise make the faster platform look worse)."""
    return (1, row["per_week"]) if row["risk_profit"] > 0 else (0, row["risk_profit"])


def analyze(product, raw, pool, settings, learned):
    comps = gather_comps(product, raw, pool, settings)
    cost, inbound = buy_cost(product, settings)
    per = {}
    for plat, cfg in settings["platforms"].items():
        if not cfg.get("enabled", True):
            continue
        stats = comp_stats(comps[plat])
        row = {"platform": plat, "label": cfg["label"], "stats": stats,
               "comps": sorted(comps[plat], key=lambda c: abs(c["adj_price"] - (stats or {}).get("median", 0)))[:15]}
        per[plat] = row
        if not stats:
            row["note"] = ("Paste comps with the bookmarklet" if plat in ("grailed", "sellpy")
                           else "No matching listings found")
            continue
        price = stats["median"] * _factor(learned, plat, product["brand"], "price")
        if product.get("retail"):
            price = min(price, product["retail"] * 1.1)
        conf = stats["n_eff"] / (stats["n_eff"] + 3)
        fees = platform_fees(price, cfg)
        rr = _return_rate(learned, plat, cfg.get("return_rate", 0))
        returns = rr * (cfg.get("return_cost", 0) + cfg.get("relist_markdown", 0) * price)
        profit = price - fees - cost - cfg.get("outbound_shipping", 0) - returns
        # Few comps -> assume we land nearer the low end of what similar items fetch. With very few
        # comps the observed spread means little, so assume at least ±35%.
        spread = max(price - stats["p25"] * _factor(learned, plat, product["brand"], "price"), 0.35 * price)
        risk = (1 - conf) * spread
        dem, dem_note = demand_factor(plat, stats, raw)
        days = cfg["base_days"] * dem * tier_factor(plat, product) * _factor(learned, plat, product["brand"], "days")
        days = round(min(max(days, 3), 180))
        weeks = (days + settings["handling_days"]) / 7
        row.update({
            "price": round(price, 2), "list_price": nice_price(price * (1 + cfg.get("list_markup", 0))),
            "fees": round(fees, 2), "outbound": cfg.get("outbound_shipping", 0), "returns": round(returns, 2),
            "return_rate": round(rr, 3), "profit": round(profit, 2), "risk": round(risk, 2),
            "risk_profit": round(profit - risk, 2), "confidence": round(conf, 2), "days": days,
            "demand_note": dem_note, "per_week": round((profit - risk) / weeks, 2),
            "roi": round((profit - risk) / cost, 3) if cost else None,
        })
    ranked = [r for r in per.values() if "price" in r]
    best = max(ranked, key=rank_key, default=None)
    return {
        "buy_cost": cost, "inbound_shipping": inbound, "platforms": per,
        "best": best["platform"] if best else None,
        "best_summary": {k: best[k] for k in ("price", "list_price", "profit", "risk_profit", "days",
                                                "per_week", "confidence")} | {"n_eff": best["stats"]["n_eff"]}
                        if best else None,
        "worth_it": bool(best and best["risk_profit"] >= settings["min_profit"]
                         and best["stats"]["n_eff"] >= settings["min_evidence"]),
    }
