"""Listing text per platform: title, description, tags and a suggested price.

`template_listing()` works offline. `ai_listing()` asks Claude to write it (uses the item
photos too) when the `anthropic` package is installed and an API key / `ant auth login`
profile is available; the UI falls back to the template otherwise.
"""
import json

STYLE = {
    "vinted": "Vinted: friendly, plain language, short title (brand + item + key detail + size), "
              "condition stated up front, bullet details, a few relevant hashtags at the end of the "
              "description. Buyers search by brand and item words.",
    "grailed": "Grailed: menswear/streetwear audience, title is 'Brand Item Name' with model/season if "
               "known, description is factual and detailed (fit, fabric, measurements to fill in, "
               "retail price), no emoji; tags are style keywords.",
    "vestiaire": "Vestiaire Collective: luxury marketplace, sober and precise. Title is the model "
                 "name; the description lists material, colour, size, condition ('Never worn, with "
                 "tag') and details. Vestiaire authenticates, so mention tags and original packaging.",
    "sellpy": "Sellpy: Sellpy photographs, prices and writes the listing itself after you send the "
              "item in a Sellpy bag, so only a short note for the bag is useful.",
}


def _facts(p):
    type_ = p.get("type") or "item"
    season = f"{p['season']} {p['year']}" if p.get("season") and p.get("year") else (p.get("season") or "")
    return {
        "brand": p.get("brand") or "",
        "type": type_,
        "type_title": type_.title() if type_ != "t-shirt" else "T-shirt",
        "colors": ", ".join(p.get("colors") or []),
        "color": (p.get("colors") or [""])[0],
        "size": " / ".join(p.get("sizes") or []) or "see photos",
        "season": season,
        "gender": {"women": "Women's", "men": "Men's"}.get(p.get("gender"), ""),
        "retail": p.get("retail"),
        "details": p.get("details") or "",
    }


def template_listing(product, platform, price=None, ships_from=""):
    f = _facts(product)
    retail = f"Retail price €{f['retail']:.0f}. " if f["retail"] else ""
    tags = [f["brand"], f["type"], f["color"], "new with tags"]
    if platform == "vinted":
        title = " ".join(x for x in [f["brand"], f["type_title"], f["color"], f"size {f['size']}"] if x)
        desc = (f"Brand new with tags, never worn.\n\n"
                f"• Brand: {f['brand']}\n• Item: {f['gender']} {f['type']}\n• Size: {f['size']}\n"
                + (f"• Colour: {f['colors']}\n" if f["colors"] else "")
                + (f"• Season: {f['season']}\n" if f["season"] else "")
                + (f"• Details: {f['details']}\n" if f["details"] else "")
                + f"\n{retail}Smoke-free home, shipped quickly and carefully packed.\n\n"
                + " ".join("#" + t.replace(" ", "").lower() for t in tags if t))
    elif platform == "grailed":
        title = " ".join(x for x in [f["brand"], f["season"], f["type_title"]] if x)
        desc = (f"{f['brand']} {f['type']}{', ' + f['colors'] if f['colors'] else ''}. "
                f"New with tags, never worn.\n\nTagged size: {f['size']}\n"
                + (f"Season: {f['season']}\n" if f["season"] else "")
                + (f"Fabric / details: {f['details']}\n" if f["details"] else "")
                + "Measurements (flat): pit to pit __ cm, length __ cm, sleeve __ cm\n\n"
                + f"{retail}Ships {'from ' + ships_from + ', ' if ships_from else ''}tracked.")
        tags = [f["brand"], f["type"], f["color"], "deadstock", "nwt"]
    elif platform == "vestiaire":
        title = " ".join(x for x in [f["brand"], f["color"].title() if f["color"] else "", f["type_title"]] if x)
        desc = (f"{f['brand']} {f['type']} in {f['colors'] or 'colour as pictured'}. "
                f"Never worn, with tag.\n\nSize: {f['size']}\n"
                + (f"Collection: {f['season']}\n" if f["season"] else "")
                + (f"Composition / details: {f['details']}\n" if f["details"] else "")
                + f"\n{retail}Original tags attached.")
    else:  # sellpy
        title = f"{f['brand']} {f['type']}"
        desc = (f"Note for the bag: {f['brand']} {f['type']}, size {f['size']}, new with tags. "
                + (f"{retail}" if retail else "")
                + "Sellpy sets the price and writes the listing.")
    return {"title": title[:100], "description": desc.strip(), "tags": [t for t in tags if t],
            "price": price, "source": "template"}


SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "description": {"type": "string"},
                   "tags": {"type": "array", "items": {"type": "string"}}},
    "required": ["title", "description", "tags"],
    "additionalProperties": False,
}


def ai_listing(product, platform, price=None, language="English", ships_from=""):
    """Raises RuntimeError with a readable message if Claude isn't available or declines."""
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("The anthropic package isn't installed (pip install -r requirements.txt).")
    f = _facts(product)
    facts = {k: v for k, v in f.items() if v} | {"suggested_price_eur": price,
                                                 "original_italian_title": product.get("title")}
    if ships_from and platform == "grailed":
        facts["ships_from"] = ships_from
    content = [{"type": "image", "source": {"type": "url", "url": u}} for u in (product.get("photos") or [])[:3]]
    content.append({"type": "text", "text": (
        f"Write a resale listing for this item on {platform}.\n\nPlatform style: {STYLE[platform]}\n\n"
        f"Item facts (from the shop it was bought from; the photos are the shop's photos):\n"
        f"{json.dumps(facts, ensure_ascii=False, indent=1)}\n\n"
        f"Write in {language}. Use only facts given or clearly visible in the photos; for anything "
        f"unknown (measurements), leave a fill-in blank like '__ cm'. Title under 80 characters. "
        f"Give 3-8 tags people would search for.")})
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model="claude-opus-5-5",
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError:
        raise RuntimeError("No valid Anthropic API key: set ANTHROPIC_API_KEY or run `ant auth login`, "
                           "then restart the app.")
    except anthropic.RateLimitError:
        raise RuntimeError("Claude API rate limit reached; try again in a minute.")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise RuntimeError("Couldn't reach the Claude API (network).")
    except anthropic.AnthropicError as e:
        raise RuntimeError(f"Claude API error: {e}")
    except TypeError:  # the SDK raises this when no API key / profile is configured at all
        raise RuntimeError("No Anthropic API key found: set ANTHROPIC_API_KEY (or run `ant auth login`), "
                           "then restart the app. The template text above works without it.")
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write this listing; use the template text.")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if not text:
        raise RuntimeError(f"Claude returned no text (stop reason: {resp.stop_reason}).")
    data = json.loads(text)
    return {"title": data["title"][:100], "description": data["description"],
            "tags": data["tags"][:10], "price": price, "source": "claude"}


def all_listings(product, analysis, ships_from=""):
    out = {}
    for plat, row in (analysis or {}).get("platforms", {}).items():
        out[plat] = template_listing(product, plat, row.get("list_price"), ships_from)
    return out
