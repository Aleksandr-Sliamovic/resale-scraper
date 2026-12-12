"""Garment-type vocabulary shared by the Sotto Sotto client and comparable matching.

Sotto Sotto names items in Italian ("Isabel Marant Maglia"); resale listings are titled in
whatever language the seller uses. Each type has:
  search: the word to put in a search on a site in that language
GARMENT_WORDS (below) says which type(s) a word in a resale title means, so a comparable is
only kept when it's the same kind of garment (a coat isn't priced from jackets).
"""
import re
import unicodedata

TYPES = {
    "sweater": {"it": ["maglia", "maglione", "pullover", "dolcevita"],
                "search": {"en": "sweater", "nl": "trui", "fr": "pull", "de": "pullover", "it": "maglione"}},
    "cardigan": {"it": ["cardigan"],
                 "search": {"en": "cardigan", "nl": "vest", "fr": "cardigan", "de": "cardigan", "it": "cardigan"}},
    "sweatshirt": {"it": ["felpa"],
                   "search": {"en": "sweatshirt", "nl": "sweater", "fr": "sweat", "de": "sweatshirt", "it": "felpa"}},
    "t-shirt": {"it": ["tshirt", "t-shirt", "t shirt", "maglietta"],
                "search": {"en": "t-shirt", "nl": "t-shirt", "fr": "t-shirt", "de": "t-shirt", "it": "t-shirt"}},
    "polo": {"it": ["polo"],
             "search": {"en": "polo", "nl": "polo", "fr": "polo", "de": "polo", "it": "polo"}},
    "top": {"it": ["top", "canotta", "body"],
            "search": {"en": "top", "nl": "top", "fr": "top", "de": "top", "it": "top"}},
    "shirt": {"it": ["camicia", "blusa", "blouse"],
              "search": {"en": "shirt", "nl": "blouse", "fr": "chemise", "de": "bluse", "it": "camicia"}},
    "dress": {"it": ["abito", "vestito", "abito donna"],
              "search": {"en": "dress", "nl": "jurk", "fr": "robe", "de": "kleid", "it": "abito"}},
    "skirt": {"it": ["gonna", "minigonna"],
              "search": {"en": "skirt", "nl": "rok", "fr": "jupe", "de": "rock", "it": "gonna"}},
    "trousers": {"it": ["pantalone", "pantaloni"],
                 "search": {"en": "trousers", "nl": "broek", "fr": "pantalon", "de": "hose", "it": "pantaloni"}},
    "jeans": {"it": ["jeans", "denim"],
              "search": {"en": "jeans", "nl": "jeans", "fr": "jean", "de": "jeans", "it": "jeans"}},
    "shorts": {"it": ["short", "shorts", "bermuda"],
               "search": {"en": "shorts", "nl": "short", "fr": "short", "de": "shorts", "it": "shorts"}},
    "jumpsuit": {"it": ["tuta", "jumpsuit", "jumpsuite"],
                 "search": {"en": "jumpsuit", "nl": "jumpsuit", "fr": "combinaison", "de": "jumpsuit", "it": "tuta"}},
    "coat": {"it": ["coat", "cappotto", "trench", "parka", "impermeabile", "capospalla", "giaccone"],
             "search": {"en": "coat", "nl": "jas", "fr": "manteau", "de": "mantel", "it": "cappotto"}},
    "down jacket": {"it": ["down", "piumino", "piumini"],
                    "search": {"en": "down jacket", "nl": "donsjas", "fr": "doudoune", "de": "daunenjacke", "it": "piumino"}},
    "jacket": {"it": ["giacca", "giubbotto", "giubbino", "jacket", "bomber", "blazer"],
               "search": {"en": "jacket", "nl": "jas", "fr": "veste", "de": "jacke", "it": "giacca"}},
    "gilet": {"it": ["smanicato", "gilet"],
              "search": {"en": "gilet", "nl": "bodywarmer", "fr": "gilet", "de": "weste", "it": "smanicato"}},
    "suit": {"it": ["completo", "abito uomo", "costume"],
             "search": {"en": "suit", "nl": "pak", "fr": "costume", "de": "anzug", "it": "completo"}},
    "swimwear": {"it": ["costume da bagno", "bikini", "swimwear", "mare"],
                 "search": {"en": "bikini", "nl": "bikini", "fr": "maillot", "de": "bikini", "it": "bikini"}},
    "sneakers": {"it": ["sneakers", "sneaker"],
                 "search": {"en": "sneakers", "nl": "sneakers", "fr": "baskets", "de": "sneaker", "it": "sneakers"}},
    "boots": {"it": ["stivali", "stivaletti", "stivale", "boots", "anfibi"],
              "search": {"en": "boots", "nl": "laarzen", "fr": "bottes", "de": "stiefel", "it": "stivali"}},
    "shoes": {"it": ["scarpe", "scarpa", "decollete", "décolleté", "mocassini", "sandali", "ballerine", "slingback"],
              "search": {"en": "shoes", "nl": "schoenen", "fr": "chaussures", "de": "schuhe", "it": "scarpe"}},
    "bag": {"it": ["borsa", "borse", "pochette", "zaino", "clutch", "tote", "shopper"],
            "search": {"en": "bag", "nl": "tas", "fr": "sac", "de": "tasche", "it": "borsa"}},
    "wallet": {"it": ["portafoglio", "portacarte", "portamonete"],
               "search": {"en": "wallet", "nl": "portemonnee", "fr": "portefeuille", "de": "geldbörse", "it": "portafoglio"}},
    "belt": {"it": ["cintura"],
             "search": {"en": "belt", "nl": "riem", "fr": "ceinture", "de": "gürtel", "it": "cintura"}},
    "scarf": {"it": ["sciarpa", "foulard", "stola"],
              "search": {"en": "scarf", "nl": "sjaal", "fr": "écharpe", "de": "schal", "it": "sciarpa"}},
    "hat": {"it": ["cappello", "berretto", "cuffia"],
            "search": {"en": "hat", "nl": "muts", "fr": "bonnet", "de": "mütze", "it": "cappello"}},
}

# Sotto Sotto "subcategory_*" tag values and product types that aren't Italian words above.
ALIASES = {"coat": "coat", "jacket": "jacket", "down": "down jacket", "knitwear": "sweater",
           "sweater": "sweater", "dress": "dress", "skirt": "skirt", "pants": "trousers",
           "trousers": "trousers", "shirt": "shirt", "blouse": "shirt", "tshirt": "t-shirt",
           "t-shirt": "t-shirt", "top": "top", "shorts": "shorts", "short": "shorts", "jeans": "jeans",
           "cardigan": "cardigan", "sweatshirt": "sweatshirt", "bag": "bag", "bags": "bag",
           "shoes": "shoes", "sneakers": "sneakers", "boots": "boots", "vest": "gilet", "gilet": "gilet",
           "jumpsuit": "jumpsuit", "suit": "suit", "belt": "belt", "scarf": "scarf", "hat": "hat",
           "borse": "bag", "scarpe": "shoes", "polo": "polo"}

COLORS = {"nero": "black", "bianco": "white", "beige": "beige", "blu": "blue", "rosso": "red",
          "verde": "green", "grigio": "grey", "marrone": "brown", "rosa": "pink", "giallo": "yellow",
          "viola": "purple", "arancione": "orange", "oro": "gold", "argento": "silver",
          "azzurro": "light blue", "panna": "cream", "multicolore": "multicolour", "bordeaux": "burgundy",
          "fantasia": "print", "cammello": "camel", "avorio": "ivory", "celeste": "light blue"}


def fold(text):
    """Lowercase, strip accents and punctuation: 'Chloé / Étoile' -> 'chloe etoile'."""
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def detect_type(*candidates):
    """First garment type recognised in the candidates (tag values, product type, title words)."""
    for cand in candidates:
        f = fold(cand)
        if not f:
            continue
        if f in ALIASES:
            return ALIASES[f]
        for t, spec in TYPES.items():
            if f in (fold(w) for w in spec["it"]):
                return t
    for cand in candidates:  # fall back to any word of a multi-word value/title
        words = fold(cand).split()
        for w in reversed(words):
            if w in ALIASES:
                return ALIASES[w]
            for t, spec in TYPES.items():
                if w in (fold(x) for x in spec["it"]):
                    return t
    return None


GENDER_WORDS = {
    "men": {"search": {"en": "men", "nl": "heren", "fr": "homme", "de": "herren", "it": "uomo"},
            "match": ["men", "mens", "man", "heren", "herenjas", "homme", "hommes", "herren", "uomo", "male"]},
    "women": {"search": {"en": "women", "nl": "dames", "fr": "femme", "de": "damen", "it": "donna"},
              "match": ["women", "womens", "woman", "dames", "dameskleding", "femme", "femmes", "damen",
                        "donna", "lady", "ladies", "female"]},
}


def title_other_gender(title, gender):
    """True if the title says it's for the other gender ('Manteau homme' for a women's item)."""
    other = {"men": "women", "women": "men"}.get(gender)
    if not other:
        return False
    words = f" {fold(title)} "
    return any(f" {w} " in words for w in GENDER_WORDS[other]["match"])


# ---- what garment a resale title is about ----------------------------------------------------
# (types, strong, words). A strong word names the garment, so it rules out every type it
# doesn't list ("jacket" rules out coat). A weak word only counts when nothing strong says
# otherwise: modifiers like "denim", "short", "polo" (also a brand) or "top" ("top quality").
# Multi-word phrases are matched first and consumed, so "t shirt" isn't also "shirt" and
# "jeans jas" is a jacket, not jeans.
_OUTER = ("coat", "jacket", "down jacket")
_FOOT = ("shoes", "sneakers", "boots")
GARMENT_WORDS = [
    # phrases
    (("t-shirt",), True, ["t shirt", "t shirts", "tee shirt", "polo t shirt"]),
    (("dress",), True, ["shirt dress", "robe chemise", "chemise dress", "t shirt dress", "t shirt jurk",
                        "sweater dress", "jersey dress", "knit dress", "polo dress", "jurk blouse"]),
    (("polo",), True, ["polo shirt", "polo shirts", "poloshirt", "polo hemd", "polo maglia"]),
    (("shirt", "jacket"), True, ["overshirt", "overshirts", "shacket", "surchemise"]),
    ((), False, ["veste s", "veste m", "veste l", "veste xs", "veste xl", "veste bene", "veste grande",
                 "veste piccolo", "veste regolare", "veste una", "veste come"]),  # Italian "veste" = fits
    (("shirt",), True, ["button down", "jeans shirt", "denim shirt", "jeans hemd", "spijkerblouse"]),
    (("jacket",), True, ["jeans jas", "jeans jasje", "jeans jacket", "jean jacket", "denim jacket",
                         "veste en jean", "giacca di jeans", "giacca jeans", "jeansjacke", "spijkerjas",
                         "shirt jacket", "sweat jacket", "trucker jacket"]),
    (("down jacket",), True, ["down jacket", "down coat", "puffer jacket", "puffer coat", "gewatteerde jas",
                              "quilted down", "daunen jacke"]),
    (("gilet",), True, ["down vest", "puffer vest", "gilet piumino", "piumino smanicato", "bodywarmer"]),
    (("shorts",), True, ["korte broek", "jeans short", "jeans shorts", "denim short", "denim shorts",
                         "hot pants", "short broek"]),
    (("trousers",), True, ["sweat pants", "sweatpants", "jogging broek", "jogging pants", "track pants", "pantaloni tuta", "pantalone tuta", "pantalon de survetement"]),
    (("swimwear",), True, ["costume da bagno", "maillot de bain", "swim shorts", "zwembroek", "zwempak",
                           "badeanzug", "badehose"]),
    (("wallet",), True, ["card holder", "porte cartes", "porte monnaie", "card case"]),
    (("top",), True, ["tank top", "crop top", "tanktop", "croptop"]),
    (("top", "t-shirt", "dress", "shirt"), False, ["cap sleeve", "cap sleeves"]),
    (("bag",), True, ["sac a main", "sac main"]),
    # single words
    (("sweater", "sweatshirt"), True, ["sweater", "sweaters"]),   # Dutch "sweater" = sweatshirt
    (("sweater",), True, ["jumper", "pullover", "maglione", "trui", "coltrui", "turtleneck", "col roule",
                          "dolcevita", "lupetto", "pulli", "pull", "strickpullover", "rollkragenpullover", "maglioncino", "truitje", "sueter", "jersei"]),
    (("sweater",), False, ["knit", "knitted", "knitwear", "maglia", "maglieria", "strick", "tricot"]),
    (("sweater", "t-shirt"), False, ["jersey"]),
    (("cardigan",), True, ["cardigan", "cardigans", "strickjacke", "gilet en maille"]),
    (("cardigan", "gilet"), False, ["vest", "gilet"]),  # Dutch/French vest/gilet = cardigan; English vest = gilet
    (("sweatshirt",), True, ["sweatshirt", "hoodie", "hoody", "felpa", "kapuzenpullover", "crewneck", "sudadera", "moletom"]),
    (("sweatshirt", "sweater"), False, ["sweat"]),
    (("t-shirt",), True, ["tshirt", "tee", "tees", "maglietta", "longsleeve", "camiseta", "magliette"]),
    (("polo",), False, ["polo"]),
    (("top",), True, ["camisole", "canotta", "debardeur", "bustier", "corset"]),
    (("top",), False, ["top", "body"]),
    (("shirt",), True, ["shirt", "shirts", "blouse", "blouses", "camicia", "camicie", "camicetta", "blusa",
                        "chemise", "chemisier", "bluse", "hemd", "overhemd", "hemdbluse", "camisa", "camisas", "chemises", "camisia"]),
    (("dress",), True, ["dress", "dresses", "jurk", "jurkje", "kleid", "kleidchen", "vestito", "vestitino",
                        "robe", "minikleid", "sommerkleid", "abendkleid", "kleedje", "vestido", "robes"]),
    (("dress", "suit"), True, ["abito"]),
    (("skirt",), True, ["skirt", "skirts", "rok", "rokje", "jupe", "gonna", "minigonna", "minirock",
                        "midirock", "falda", "jupes", "minijupe", "saia", "longuette", "rokken", "gonnellone", "gonnellina"]),
    (("skirt",), False, ["rock"]),
    (("skirt", "dress"), False, ["tubino"]),
    (("trousers",), True, ["trousers", "pants", "broek", "pantalon", "pantalone", "pantaloni", "chino", "chinos",
                           "jogger", "joggers", "hose", "leggings", "culotte", "pantalones", "calcas", "pantalaccio", "pantaleggins", "pantalons"]),
    (("jeans",), True, ["spijkerbroek", "jeansbroek"]),
    (("jeans",), False, ["jeans", "jean", "denim"]),
    (("shorts",), True, ["shorts", "bermuda", "bermudas", "pantaloncini"]),
    (("shorts",), False, ["short"]),
    (("trousers",), False, ["cargo", "jogging"]),
    (("jumpsuit",), False, ["tuta"]),
    (("jumpsuit",), True, ["jumpsuit", "playsuit", "combinaison", "overall", "salopette", "dungarees", "mono", "tuta"]),
    (_OUTER, True, ["jas", "jassen", "giaccone", "capospalla", "outerwear"]),
    (("coat", "down jacket"), True, ["parka"]),
    (("coat",), True, ["coat", "coats", "overcoat", "topcoat", "peacoat", "caban", "manteau", "mantel",
                       "cappotto", "trench", "trenchcoat", "impermeabile", "winterjas", "regenjas",
                       "wollmantel", "duffle", "manteaux", "casaco", "sobretudo", "abrigo", "lammy", "cappotti", "cappottino", "spolverino", "soprabito", "eskimo"]),
    (("down jacket",), True, ["puffer", "doudoune", "donsjas", "pufferjas", "piumino", "piumini", "daunenjacke",
                              "daunenmantel", "steppjacke", "pufferjacke", "donsparka", "doudounes"]),
    (("down jacket",), False, ["down", "quilted", "padded", "gewatteerd"]),
    (("jacket",), True, ["jacket", "jackets", "blazer", "blazers", "bomber", "jasje", "colbert", "veste",
                         "jacke", "giacca", "giubbotto", "blouson", "chaqueta", "biker", "perfecto", "windbreaker", "antivento", "sahariana", "giacchino", "giubbottino", "giubbino"]),
    (("gilet",), True, ["weste", "smanicato", "bodywarmer"]),
    (("suit",), True, ["suit", "suits", "pak", "anzug", "completo", "tailleur", "kostuum", "herenpak", "trouwpak", "pakken", "smoking", "traje"]),
    (("suit", "swimwear"), True, ["costume"]),
    (("swimwear",), True, ["bikini", "swimsuit", "swimwear", "badpak", "maillot", "monokini"]),
    (("swimwear",), False, ["swim"]),
    (_FOOT, True, ["shoes", "shoe", "schoenen", "chaussures", "schuhe", "scarpe", "scarpa", "zapatos", "chaussure"]),
    (("sneakers",), True, ["sneaker", "sneakers", "baskets", "trainers", "turnschuhe", "basket", "zapatillas"]),
    (("shoes",), True, ["pumps", "heels", "loafer", "loafers", "mocassin", "mocassins", "mocassini", "sandal",
                        "sandals", "sandalen", "sandali", "sandales", "escarpins", "mules", "ballerina", "ballerinas",
                        "ballerine", "slingback", "slingbacks", "decollete", "espadrilles", "slippers", "instappers",
                        "flats", "stiletto", "stilettos", "pantoletten", "derby", "brogues", "pump", "mocasines", "mocassino", "tacones", "sandalias"]),
    (("boots",), True, ["boot", "boots", "laarzen", "laars", "enkellaars", "enkellaarsjes", "bottes", "bottines",
                        "stiefel", "stiefeletten", "stivali", "stivaletti", "stivale", "anfibi", "booties"]),
    (("bag",), True, ["bag", "bags", "tas", "tasje", "tassen", "handtas", "schoudertas", "sac",
                      "borsa", "borse", "borsetta", "clutch", "tote", "pochette", "handbag",
                      "shopper", "backpack", "rugzak", "zaino", "crossbody", "bolso"]),
    (("bag",), False, ["tasche", "handtasche"]),  # Italian "tasche" = pockets
    (("wallet",), True, ["wallet", "portemonnee", "portefeuille", "geldborse", "geldbeutel", "portafoglio",
                         "cardholder", "portacarte", "portamonete", "pasjeshouder", "purse", "kaarthouder", "cartera"]),
    (("belt",), False, ["belt", "riem", "ceinture", "gurtel", "cintura", "cinturon"]),
    (("scarf",), True, ["scarf", "sjaal", "echarpe", "foulard", "schal", "sciarpa", "stole", "stola", "shawl"]),
    (("hat",), True, ["hat", "cap", "beanie", "muts", "bonnet", "chapeau", "mutze", "cappello", "berretto",
                      "cuffia", "baseballcap"]),
    (("hat",), False, ["pet"]),
]
# Other types a garment's title may also name without being a different item: a suit's listing
# names its jacket and trousers, a puffer gilet may say "piumino".
ALLOWED_ALSO = {"suit": {"jacket", "trousers", "skirt"}, "jeans": {"trousers"}, "gilet": {"down jacket"}}

_PHRASES = sorted(((fold(w), set(types), strong) for types, strong, words in GARMENT_WORDS for w in words),
                  key=lambda x: (-len(x[0].split()), -len(x[0])))
# Dutch/German glue words together ("kokerrok", "Herrenhemd", "zomerjurk"): a leftover word
# ending in one of these counts as that word. Ambiguous endings ("pak": trainingspak) are left out.
_COMPOUND_HEADS = sorted(["jasje", "jas", "mantel", "jacke", "rok", "rock", "jurk", "jurkje", "kleid",
                          "broek", "hemd", "bluse", "blouse", "pullover", "trui", "schoenen", "schuhe",
                          "laarzen", "stiefel", "tasche", "tassen", "tas", "sjaal", "muts", "riem", "vestje"], key=len, reverse=True)
_WORD = {p: (types, strong) for p, types, strong in _PHRASES if " " not in p}
_WORD["vestje"] = ({"cardigan", "gilet"}, False)


def garment_hits(text, ignore=()):
    """[(types, strong)] for the garment words in `text`, after removing brand names in `ignore`."""
    t = f" {fold(text)} "
    for b in ignore:
        fb = fold(b)
        if fb:
            t = t.replace(f" {fb} ", " | ")
    hits = []
    for phrase, types, strong in _PHRASES:
        key = f" {phrase} "
        while key in t:
            hits.append((types, strong))
            t = t.replace(key, " | ", 1)
    for w in t.split():
        for head in _COMPOUND_HEADS:
            if len(w) >= len(head) + 3 and w.endswith(head):
                hits.append(_WORD[head])
                break
    return hits


def refine_type(type_, details):
    """Sotto Sotto tags all outerwear "coat"; its description's "MODELLO: Giubbotto in denim" line
    says what it really is (jacket, down jacket, gilet...). Use it when it names exactly one type."""
    m = re.search(r"MODELLO:\s*([^,:]{2,60}?)(?:,|\s+[A-Z]{4,}:|$)", details or "", re.I)
    if not m:
        return type_
    strong = [types for types, s in garment_hits(m.group(1)) if s]
    if not strong:
        return type_
    common = set.intersection(*strong)
    if len(common) != 1:
        return type_
    new = next(iter(common))
    if type_ in _OUTER + ("gilet",) or type_ is None:
        return new if new in _OUTER + ("gilet",) or type_ is None else type_
    return type_


# When a word leaves several types open ("jas", "parka", "schoenen"), take the most common one.
_PREFER = ["jacket", "coat", "down jacket", "shoes", "sneakers", "boots", "sweater", "sweatshirt",
           "dress", "suit", "trousers", "jeans", "shirt"]

CATEGORY_OF = {"sneakers": "shoes", "boots": "shoes", "shoes": "shoes", "bag": "bags", "wallet": "bags",
               "belt": "accessories", "scarf": "accessories", "hat": "accessories"}


def classify(*texts, brands=(), lang="en"):
    """Garment type from shop texts in any of the supported languages (title first, then
    category/breadcrumb strings). Strong words must agree; weak ones decide only on their own.
    `lang` settles "vest": a cardigan in Dutch, a gilet in English ("gilet" is a gilet in both)."""
    for text in texts:
        if not text:
            continue
        hits = [(t, s) for t, s in garment_hits(text, brands) if t]
        strong = [t for t, s in hits if s]
        pool = set.intersection(*strong) if strong else set()
        if strong and not pool:          # "jeans jacket" etc. already resolved by phrases;
            pool = strong[-1]            # otherwise the last garment word names the item
        if not strong and hits:
            pool = set.intersection(*(t for t, _ in hits)) or hits[-1][0]
        if pool == {"cardigan", "gilet"}:
            return "cardigan" if lang == "nl" and "gilet" not in fold(text).split() else "gilet"
        pick = next((t for t in _PREFER if t in pool), None) or next((t for t in TYPES if t in pool), None)
        if pick:
            return pick
    return detect_type(*texts)


def category_of(type_):
    return CATEGORY_OF.get(type_, "clothing" if type_ else None)


def title_matches_type(title, type_, brands=(), description=None):
    """True if a resale listing is the same kind of garment as `type_`.

    Every strong garment word in the title must allow `type_` (or be one the type allows,
    like a suit's jacket), and at least one word must point to it. The description is only
    used when the title names no garment at all."""
    if type_ not in TYPES:
        return True
    hits = garment_hits(title, brands)
    if not hits and description:
        hits = garment_hits(description, brands)
    allowed = ALLOWED_ALSO.get(type_, set())
    if any(strong and type_ not in types and not types <= allowed for types, strong in hits):
        return False
    return any(type_ in types for types, _ in hits)


def search_term(type_, lang):
    spec = TYPES.get(type_)
    return spec["search"].get(lang, spec["search"]["en"]) if spec else ""


# Words that mark a cheaper diffusion / sub-line: "Isabel Marant Etoile", "Max Mara Weekend".
LINE_WORDS = {"etoile", "mm6", "weekend", "studio", "leisure", "kids", "junior", "baby", "boutique",
              "underwear", "beachwear", "golf", "pour"}


# Same brand under another name (old names, common spellings), folded.
BRAND_ALIASES = {"maison martin margiela": "maison margiela", "martin margiela": "maison margiela",
                 "d g": "dolce gabbana", "dolce e gabbana": "dolce gabbana", "dolce and gabbana": "dolce gabbana",
                 "ysl": "saint laurent", "yves saint laurent": "saint laurent", "c p company": "cp company"}


def _brand_fold(text):
    t = f" {fold(text)} "
    for k, v in BRAND_ALIASES.items():
        t = t.replace(f" {k} ", f" {v} ")
    return t.strip()


def brand_matches(brand, candidate, is_brand_field=False):
    """Same brand, same line: 'Isabel Marant' matches 'ISABEL MARANT' and 'Isabel Marant Jumper'
    but not 'Isabel Marant Etoile Jumper'; 'Mm6 Maison Margiela' matches 'MM6 Maison Margiela'.

    is_brand_field: `candidate` is the listing's own brand field rather than its title, so the
    names must contain one another ('Golden Craft 1957' is not 'Golden Goose')."""
    a, b = _brand_fold(brand), _brand_fold(candidate)
    if not a or not b:
        return False
    if f" {a} " in f" {b} ":
        rest = f" {b} ".replace(f" {a} ", " ", 1).split()
        # a sub-line word right after the brand means a different line ("... Etoile Jumper")
        return not (rest and rest[0] in LINE_WORDS and rest[0] not in a.split())
    if f" {b} " in f" {a} " or a.replace(" ", "") == b.replace(" ", ""):
        return True
    if is_brand_field:
        return False
    # Title without the full brand name: its first two distinctive words ('golden craft', not just
    # 'golden'), or a first word with a digit, which is distinctive on its own ('mm6').
    aw = [w for w in a.split() if len(w) > 2 and not w.isdigit()]
    bw = set(b.split())
    if not aw:
        return False
    if any(ch.isdigit() for ch in aw[0]):
        return aw[0] in bw
    return all(w in bw for w in aw[:2])
