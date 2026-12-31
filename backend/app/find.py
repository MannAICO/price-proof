"""One photo or a name in, the cheapest shops out.

1. Gemini reads the product name from the photo (skipped when the name is typed).
2. SerpApi searches Google Shopping. The visitor picks the exact product.
3. SerpApi lists the shops that sell that product. Plain Python works out delivery, price per kg and the cheapest one.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import median
from typing import Optional
from urllib.parse import parse_qs, quote, quote_plus, urlsplit

import httpx
from pydantic import BaseModel

from . import config, trust
from .gemini import ReaderError

logging.getLogger("httpx").setLevel(logging.WARNING)            # its log lines hold the full address, and the key is in it
SAMPLE = Path(__file__).parent / "example_data" / "find.json"
COUNTRIES = {"in": ("India", "INR"), "us": ("United States", "USD"), "gb": ("United Kingdom", "GBP"), "ca": ("Canada", "CAD"),
             "au": ("Australia", "AUD"), "ae": ("UAE", "AED")}


class Unit(BaseModel):
    price: Decimal
    per: str                            # "1 kg", "1 litre" or "1 piece"


class Item(BaseModel):
    title: str
    shop: str
    price: Decimal
    more: bool = False                  # other shops sell it too
    shops: int = 1                      # how many shops list it under this same name
    top: Optional[Decimal] = None       # their highest price, when it isn't the same
    size: str = ""
    unit: Optional[Unit] = None
    image: str = ""
    link: str = ""
    token: str = ""                     # opens the list of shops for this product
    fits: bool = True
    why: str = ""


class Found(BaseModel):
    query: str
    country: str
    currency: str
    items: list[Item]
    best: Optional[int] = None          # the one that is clearly meant, so nobody has to choose
    example: bool = False


class Deal(BaseModel):
    """One shop's discount compared with the other shops. Facts only: today's prices can't show what it cost last month."""
    others: int                         # other shops with the same pack size
    same: int                           # how many of them ask about the same or less
    usual: Decimal                      # the middle price of the others
    below: int                          # how far this price is under that, in percent. 0 when it isn't


class Store(BaseModel):
    shop: str
    title: str
    price: Decimal
    delivery: Optional[Decimal] = None  # None: the shop didn't say
    total: Decimal
    size: str = ""
    known: bool = False                 # the shop itself says this size
    unit: Optional[Unit] = None
    link: str = ""
    token: str = ""                     # no direct link yet: this gets it when someone clicks
    warnings: list[str] = []
    counts: bool = True                 # can it be the cheapest?
    site: str = ""                      # the shop's web address, when we have it
    big: bool = False                   # on our own list of big shops
    low: bool = False                   # far below what the other shops ask
    was: Optional[Decimal] = None       # the crossed-out price the shop shows
    off: int = 0                        # the discount it claims, in percent
    abroad: bool = False                # it brings things in from other countries, so its price says little about the usual one
    city: str = ""                      # the price is for this city only, says the shop's link
    spec: str = ""                      # memory and storage, if the shop's title says it
    deal: Optional[Deal] = None         # that claim next to what other shops ask today


class Option(BaseModel):
    """One pack size, with its own cheapest shop."""
    size: str
    stores: list[Store]
    winner: Optional[int] = None
    message: str = ""


class Stores(BaseModel):
    title: str
    currency: str
    stores: list[Store]
    winner: Optional[int] = None
    by_unit: bool = False
    small: Optional[int] = None         # the least you can pay today, when the winner is a bigger pack
    saving: Optional[Decimal] = None
    message: str = ""
    versions: str = ""                  # why these may not all be the same version
    options: list[Option] = []
    chosen: Optional[int] = None        # the size that was asked for
    more: list[str] = []                # usual sizes that no shop in this list has


# ---- pack sizes

_SIZE = re.compile(r"(?<![\w.])(?:(\d{1,3})\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*(kgs?|kilograms?|gms?|grams?|g|lbs?|pounds?|ml|millilit(?:re|er)s?|lit(?:re|er)s?|ltr|l|"
                   r"capsules?|tablets?|softgels?|sachets?|pcs|pieces?)(?![\w])", re.I)
_INSIDE = re.compile(r"\s*(?:of\s+|[a-z]+\s+){0,2}(protein|bcaas?|eaas?|creatine|carbs?|sugar|leucine|glutamine|caffeine|per\b|/)", re.I)     # what one scoop holds
_BY_WEIGHT_NO = re.compile(r"\b(washing machine|washer|dryer|dumbbells?|kettlebell|weight plates?|laptop|treadmill|gym set|refrigerator|fridge|"
                           r"5g|4g|\d+\s?gb|mixer|oven|suitcase|trolley|backpack)\b", re.I)


def size_of(title: str) -> tuple[str, Decimal] | None:
    """The pack size in a title as (kind, amount in kg / litres / pieces). The largest one: '1 kg, 25 g protein' is 1 kg."""
    if _BY_WEIGHT_NO.search(title):
        return None
    best: dict[str, Decimal] = {}
    for m in _SIZE.finditer(title):
        n, u = Decimal(m[2].replace(",", ".")) * int(m[1] or 1), m[3].lower()
        if u.startswith(("kg", "kilo")):
            kind = "kg"
        elif u.startswith(("g",)):
            kind, n = "kg", n / 1000
        elif u.startswith(("lb", "pound")):
            kind, n = "kg", n * Decimal("0.45359237")
        elif u.startswith(("ml", "milli")):
            kind, n = "litre", n / 1000
        elif u.startswith("l"):
            kind = "litre"
        else:
            kind = "piece"
        if kind == "kg" and n < Decimal("0.1") and _INSIDE.match(title, m.end()):     # "25 g protein" is one scoop, not the pack
            continue
        if n > 0:
            best[kind] = max(best.get(kind, Decimal(0)), n)
    for kind in ("kg", "litre", "piece"):
        if kind in best:
            pack = re.search(r"\bpack of (\d{1,2})\b", title, re.I)
            return kind, best[kind] * (int(pack[1]) if pack and int(pack[1]) else 1)
    return None


def size_in_link(link: str) -> tuple[str, Decimal] | None:
    """Many shops leave the size out of the title but not out of the address: /biozyme-whey-2-kg-chocolate"""
    path = re.sub(r"%20|\+", "-", link.split("?")[0].split("//", 1)[-1].partition("/")[2])
    path = re.sub(r"(?<!\d)(0)[-_](\d)[-_]?(?=kg|l\b)", r"\1.\2 ", path)          # 0-5-kg is 0.5 kg
    got = size_of(re.sub(r"[-_/]", " ", path))
    return got if got and got[1] <= (30 if got[0] != "piece" else 500) else None


def _round(n: Decimal) -> Decimal:
    whole = n.quantize(Decimal(1), ROUND_HALF_UP)
    return whole if whole and abs(n - whole) <= Decimal("0.01") * whole else n              # 8.8 lb is sold as 4 kg, not as 3.99 kg


def _show(size: tuple[str, Decimal] | None) -> str:
    if not size:
        return ""
    kind, n = size[0], _round(size[1])
    if kind != "piece" and n < 1:
        kind, n = {"kg": "g", "litre": "ml"}[kind], n * 1000
    text = f"{n:.2f}".rstrip("0").rstrip(".")
    return f"{text} {kind}" + ("s" if kind in ("piece", "litre") and n != 1 else "")


def _unit(price: Decimal, size) -> Unit | None:
    if not size or size[1] < Decimal("0.02"):
        return None
    return Unit(price=(price / _round(size[1])).quantize(Decimal("0.01"), ROUND_HALF_UP), per=f"1 {size[0]}")


USUAL = {"kg": ["100 g", "200 g", "250 g", "500 g", "1 kg", "2 kg", "3 kg", "4 kg", "5 kg", "8 kg", "10 kg"],
         "litre": ["100 ml", "200 ml", "250 ml", "500 ml", "1 litre", "2 litres", "5 litres"]}


def _alike(a, b) -> bool:
    return bool(a and b and a[0] == b[0] and abs(a[1] - b[1]) <= Decimal("0.03") * max(a[1], b[1]))


_SPEC = re.compile(r"(?:(\d{1,3})\s*(?:gb)?\s*[/+]\s*)?(\d{1,4})\s?(gb|tb)\b", re.I)


def spec_of(title: str) -> str:
    """'8/256GB' and '8 GB RAM, 256 GB' are both '8 GB, 256 GB'. Empty when the title doesn't say."""
    got = set()
    for a, b, unit in _SPEC.findall(title):
        got.add(int(b) * (1024 if unit.lower() == "tb" else 1))
        if a:
            got.add(int(a))
    return ", ".join(f"{n // 1024} TB" if n >= 1024 and n % 1024 == 0 else f"{n} GB" for n in sorted(got - {0}))


def versions(ok: list[Store]) -> str:
    """One product page can mix a 512 GB and a 1 TB laptop. Say so when the titles or the prices suggest it."""
    kinds = [set(x.split(", ")) for x in {s.spec for s in ok if s.spec}]
    if any(not a <= b and not b <= a for a in kinds for b in kinds):
        return "These shops list different versions. Compare the memory and storage, not only the price."
    if len(ok) >= 3 and max(s.total for s in ok) >= min(s.total for s in ok) * Decimal("1.5"):
        return "Prices are far apart, so some shops may be listing a different version. Compare the model number and details on the shop's page."
    return ""


# ---- does a result fit what was asked for?

_EXTRA = re.compile(r"\b(case|cover|protector|tempered|charger|cable|adapter|strap|skin|sticker|sample|sachet|trial|shaker|empty|dummy|box only|manual|replacement)s?\b", re.I)
_USED = re.compile(r"\b(refurbished|renewed|pre-?owned|used|second hand|open box|unboxed)\b", re.I)
_SPECIAL = {"pro", "max", "plus", "mini", "ultra", "lite", "air", "se", "fe", "isolate", "iso", "gold", "zero", "gainer"}
_FILLER = {"the", "a", "of", "for", "with", "and", "in", "buy", "online", "price", "best", "new", "pack", "by"}


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def fit(query: str, title: str) -> str:
    """Why this result may not be the product, or '' when it fits."""
    if (m := _EXTRA.search(title)) and not re.search(rf"\b{re.escape(m[1])}", query, re.I):
        return f"Looks like something else: {m[0].lower()}"
    if (m := _USED.search(title)) and not _USED.search(query):
        return f"Not new: {m[0].lower()}"
    q, t = _words(_SIZE.sub(" ", query)) - _FILLER, _words(title)
    joined = re.sub(r"[^a-z0-9]", "", title.lower())
    def there(w: str) -> bool:
        if w in t:
            return True
        if not any(c.isdigit() for c in w):
            return w in joined
        parts = r"[\s-]*".join(re.findall(r"\d+|[^\W\d]+", w))              # 'G102' is in 'G 102', but '20 cubes' isn't in '200gm'
        return bool(re.search(rf"(?<!\d){parts}(?!\d)", title.lower()))
    missing = [w for w in sorted(q) if not there(w)]
    must = [w for w in missing if any(c.isdigit() for c in w) or w in _SPECIAL]
    if must or len(missing) > len(q) / 3:
        return "The name is different: no " + ", ".join(f"“{w}”" for w in (must or missing)[:3])
    if any(any(c.isdigit() for c in w) for w in q) and (more := sorted((t & {"pro", "max", "plus", "mini", "ultra", "lite"}) - q)):
        return f"A different model: {', '.join(more)}"                     # iPhone 18 Pro is not iPhone 18 Pro Max
    a, b = size_of(query), size_of(title)
    if a and b and not _alike(a, b):
        return f"A different size: {_show(b)}"
    if a and _COMBO.search(title) and not _COMBO.search(query):              # one 240 g packet was asked for, not three
        return "A combo of several packs"
    return ""


_SOFT = {"pure", "processed", "fresh", "natural", "premium", "original", "classic", "quality", "real", "tasty"}         # printed on packets, often left out by shops


def clear(query: str, found: list[Item]) -> Optional[int]:
    """The result to open without asking, or None when a person should choose. A wrong product is worse than one more tap."""
    asked = size_of(query)
    ok = [(k, i) for k, i in enumerate(found) if i.fits and i.token and (not asked or i.size)]
    if len(ok) == 1 and sum(i.fits for i in found) == 1:
        return ok[0][0]
    stem = lambda s: {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _words(s)}                            # cube and cubes
    want = stem(_SIZE.sub(" ", query)) - _FILLER - _SOFT
    same = [(k, i) for k, i in ok if all(w in re.sub(r"[^a-z0-9]", "", i.title.lower()) if len(w) > 3 or w.isdigit() else w in stem(i.title) for w in want)]
    return max(same, key=lambda x: (x[1].shops, -x[0]))[0] if want and same else None


# ---- SerpApi

_lock, _used, _cache = threading.Lock(), {"day": date.today(), "n": 0, "public": 0}, {}
KEEP = 3 * 3600                                                             # the same search again within three hours is free


def left() -> int:
    """Searches left today for a visitor without the code."""
    n, public = (0, 0) if _used["day"] != date.today() else (_used["n"], _used["public"])
    return max(0, min(config.SEARCH_LIMIT - n, config.PUBLIC_SEARCHES - public if config.UPLOAD_CODE else config.SEARCH_LIMIT))


def _call(params: dict, owner: bool) -> dict:
    if not config.SERPAPI_KEY:
        raise ReaderError("Searching shops isn't switched on here. Please try the example.", 503)
    key = json.dumps(params, sort_keys=True)
    with _lock:
        if key in _cache and time.monotonic() - _cache[key][0] < KEEP:
            return _cache[key][1]
        if _used["day"] != date.today():
            _used.update(day=date.today(), n=0, public=0)
        if _used["n"] >= config.SEARCH_LIMIT or (not owner and _used["public"] >= config.PUBLIC_SEARCHES):
            raise ReaderError("Today's free searches are used up. Please try the example, or come back tomorrow.", 429)
        _used["n"] += 1
        _used["public"] += not owner
    try:
        r = httpx.get(config.SERPAPI_URL, params={**params, "api_key": config.SERPAPI_KEY}, timeout=45)
        data = r.json()
    except (httpx.HTTPError, ValueError):
        raise ReaderError("The shop search didn't answer. Please try again.") from None      # "from None": the address holds the key
    if r.status_code == 429:
        raise ReaderError("This month's free searches are used up. Please try the example.", 429)
    error = str(data.get("error", "")) if isinstance(data, dict) else "?"
    if r.status_code >= 400 or (error and "any results" not in error):
        print(f"SerpApi error {r.status_code}: {error.replace(config.SERPAPI_KEY, '***')[:200]}", flush=True)
        raise ReaderError("The shop search had a problem. Please try again later.")
    with _lock:
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = (time.monotonic(), data)
    return data


def _link(v) -> str:
    """Only web addresses. Odd characters are written safely, so a real link isn't lost because of a space."""
    if not isinstance(v, str) or not re.match(r"https://[\w.-]+(/|\?|$)", v):
        return ""
    return quote(v, safe=":/?&=#%+,;@!$*()[]~-._|")


def city_of(link: str) -> str:
    """Grocery shops have one price for each city: ...?city=Jabalpur&pin=482007"""
    got = parse_qs(urlsplit(link).query).get("city", [""])[0].strip()
    return got.title() if re.fullmatch(r"[A-Za-z][A-Za-z .-]{1,39}", got) else ""


def on_google(shop: str, title: str) -> str:
    """When there is no link to the shop's page: a search that finds this product at this shop."""
    return f"https://www.google.com/search?q={quote_plus(f'{shop} {title}'[:180])}"


def shop_link(token: str, shop: str, title: str, owner: bool) -> str:
    """The shop's own page. It takes one search, so it's looked up only when someone clicks."""
    try:
        data = _call({"engine": "google_immersive_product", "page_token": token, "more_stores": "true"}, owner)
    except ReaderError:                                                     # limit reached or no answer: still take them somewhere useful
        return on_google(shop, title)
    same = [s for s in (data.get("product_results") or {}).get("stores") or [] if str(s.get("name") or "").strip().lower() == shop.strip().lower() and _link(s.get("link"))]
    want = size_of(title)
    same.sort(key=lambda s: not _alike(size_of(str(s.get("title") or "")), want))
    return _link(same[0]["link"]) if same else on_google(shop, title)


def _money(v) -> Decimal | None:
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
        return d if d >= 0 else None
    except Exception:
        return None


_COMBO = re.compile(r"\bcombo\b|\b(?:twin|multi|value)[- ]?pack\b|\b(?:pack|set) of (?:[2-9]|\d\d)\b", re.I)


_TRADE = re.compile(r"\b(hyperpure|udaan|jumbotail|indiamart|tradeindia)\b", re.I)      # for restaurants and shopkeepers: other people often can't order


_IMPORT = re.compile(r"\b(desertcart|u-?buy)\b", re.I)


def usual(found: list[Store]) -> list[Store]:
    """The shops that show what a product normally costs. An import shop can ask five times as much and make a fair price look fake."""
    return [s for s in found if not s.abroad] or found


def _same(title: str) -> str:
    """Two results with this same key are one product. Very short names, like 'Paneer 200 g', say too little,
    and a combo doesn't say if it holds two packs or three."""
    key = " ".join(re.findall(r"[a-z0-9.]+", title.lower()))
    return key if len(key.split()) > 3 and not _COMBO.search(title) else ""


def join(found: list[Item]) -> list[Item]:
    """Google can list one product once for every shop or city. Show it once, with its lowest price."""
    groups: dict[str, list[Item]] = {}
    for k, i in enumerate(found):
        groups.setdefault(_same(i.title) or f"#{k}", []).append(i)
    out = []
    for g in groups.values():
        usual = median(i.price for i in g)
        good = [i for i in g if len(g) < 3 or i.price >= usual / 2]          # one odd price mustn't become "from ₹5"
        first = min(good, key=lambda i: (not i.token, i.price))
        high = max(i.price for i in good)
        out.append(first.model_copy(update={"shops": len({i.shop for i in g}), "top": high if high > first.price else None, "more": first.more or len(g) > 1,
                                            "image": first.image or next((i.image for i in g if i.image), "")}))
    return out


def others(title: str, query: str, country: str, have: list[dict]) -> list[dict]:
    """The other shops of a joined product, from the search that was just made. It costs no new search."""
    key, main = _same(title), size_of(title)
    with _lock:
        hit = _cache.get(json.dumps(_search(query, country), sort_keys=True))
    if not key or not hit or time.monotonic() - hit[0] >= KEEP:
        return []
    named = any(size_of(str(s.get("title") or "")) or size_in_link(_link(s.get("link"))) for s in have)
    if main and have and not named:                                           # the shops on this page don't say the size, so it can't be compared
        title = ""
    names, best = [str(s.get("name") or "").lower() for s in have], {}
    for r in hit[1].get("shopping_results") or []:
        shop, price = str(r.get("source") or "")[:60], _money(r.get("extracted_price"))
        if not shop or not price or _same(str(r.get("title") or "")) != key or any(n and (n.startswith(shop.lower()) or shop.lower().startswith(n)) for n in names):
            continue
        if shop not in best or price < best[shop]["extracted_price"]:
            best[shop] = {"name": shop, "title": title, "extracted_price": price, "shipping": r.get("delivery"),
                          "extracted_original_price": r.get("extracted_old_price"), "token": str(r.get("immersive_product_page_token") or "")}
    return list(best.values())


def items(data: dict, query: str) -> list[Item]:
    out, had = [], set()
    for r in (data.get("shopping_results") or [])[:60]:
        price, title = _money(r.get("extracted_price")), str(r.get("title") or "").strip()[:200]
        if not price or not title or (title, r.get("source"), price) in had or _TRADE.search(str(r.get("source") or "")):
            continue
        had.add((title, r.get("source"), price))
        size, why = size_of(title), fit(query, title)
        out.append(Item(title=title, shop=str(r.get("source") or "Unknown shop")[:60], price=price, more=bool(r.get("multiple_sources")),
                        size=_show(size), unit=_unit(price, size), image=_link(r.get("thumbnail")), link=_link(r.get("product_link")),
                        token=str(r.get("immersive_product_page_token") or ""), fits=not why, why=why))
    asked, single = bool(size_of(query)), not _COMBO.search(query)
    return sorted(join(out), key=lambda i: (not i.fits, single and bool(_COMBO.search(i.title)), asked and not i.size))[:24]        # Google's own order inside each part


def _search(query: str, country: str) -> dict:
    return {"engine": "google_shopping", "q": query, "gl": country, "hl": "en"}


def search(query: str, country: str, owner: bool = True) -> Found:
    data = _call(_search(query, country), owner)
    got = items(data, query)
    return Found(query=query, country=country, currency=COUNTRIES[country][1], items=got, best=clear(query, got))


def stores(token: str, title: str, currency: str, owner: bool = True, query: str = "", country: str = "in") -> Stores:
    data = _call({"engine": "google_immersive_product", "page_token": token, "more_stores": "true"}, owner)
    product = data.get("product_results") or {}
    have = product.get("stores") or []
    if extra := others(title, query, country, have):
        data = {**data, "product_results": {**product, "title": product.get("title") or title, "stores": [*have[:30], *extra]}}
    return compare(data, title, currency, query)


def compare(data: dict, title: str, currency: str, query: str = "") -> Stores:
    product = data.get("product_results") or {}
    title = str(product.get("title") or title)[:200]
    main, out = size_of(title), []
    for s in (product.get("stores") or [])[:45]:
        price = _money(s.get("extracted_price"))
        if not price:
            continue
        name = str(s.get("title") or "")[:200]
        notes = " ".join(str(x) for x in s.get("details_and_offers") or [])
        ship = _money(s.get("shipping_extracted"))
        if ship is None and re.search(r"\bfree\b[^.]{0,20}\b(delivery|shipping)\b", f"{s.get('shipping') or ''} {notes}", re.I) \
                and not re.search(r"\b(over|above|orders? of)\b", notes, re.I):
            ship = Decimal(0)
        link = _link(s.get("link"))
        safe = link or on_google(str(s.get("name") or ""), name or title)
        own, total = size_of(name) or size_in_link(link), price + (ship or 0)
        size = own or main
        st = Store(shop=str(s.get("name") or "Unknown shop")[:60], title=name, price=price, delivery=ship, total=total,
                   size=_show(size), known=bool(own), unit=_unit(total, size), link=safe, city=city_of(link), spec=spec_of(name), token=str(s.get("token") or "") if not link else "")
        was = _money(s.get("extracted_original_price"))
        if was and price < was <= price * 20:
            st.was, st.off = was, int((100 * (was - price) / was).quantize(Decimal(1), ROUND_HALF_UP))
        st.site = trust.site_of(link)
        st.big = trust.big(st.shop, st.site)
        st.abroad = currency != "AED" and bool(_IMPORT.search(st.shop))
        if re.search(r"out of stock|sold out|unavailable", notes, re.I):
            st.warnings.append("Out of stock"); st.counts = False
        if m := _USED.search(f"{name} {notes}"):
            st.warnings.append(f"Not new: {m[0].lower()}"); st.counts = False
        if _TRADE.search(f"{st.shop} {st.site}"):
            st.warnings.append("Sells mainly to businesses"); st.counts = False
        if ship is None:
            st.warnings.append("Delivery cost not shown")
        if not any((o.shop, o.total, o.size, o.delivery, o.warnings) == (st.shop, st.total, st.size, st.delivery, st.warnings) for o in out):
            out.append(st)                                                  # the same shop at the same price twice helps nobody

    if any(s.known for s in out):                                           # one entry can mix sizes, so don't assume the missing ones
        for s in out:
            if not s.known:
                s.size, s.unit = "", None
                if main or len({s2.size for s2 in out if s2.known}) > 1:
                    s.warnings.append("Pack size not shown"); s.counts = False
    sizes = [size_of(s.size) for s in out]
    mixed = any(a and b and not _alike(a, b) for a in sizes for b in sizes)
    pers = [s.unit.per for s in out if s.counts and s.unit]
    per = max(set(pers), key=pers.count) if pers else ""
    by_unit = mixed and pers.count(per) >= 2
    if by_unit:
        for s in out:
            if (not s.unit or s.unit.per != per) and "Pack size not shown" not in s.warnings:
                s.warnings.append("Pack size not shown"); s.counts = False
    elif mixed:                                               # sizes can't be compared: keep only the asked size
        for s, z in zip(out, sizes):
            if not _alike(z, main):
                s.warnings.append("A different or unknown size"); s.counts = False
    worth = lambda s: s.unit.price if by_unit and s.unit else s.total
    good = [worth(s) for s in usual([s for s in out if s.counts])]
    if len(good) >= 3:
        for s in out:
            if s.counts and worth(s) < median(good) * Decimal("0.5"):       # too good to be true: never call it the cheapest
                s.warnings.append("Far cheaper than the others. It may be fake or a different size"); s.counts = False
            elif by_unit and s.counts and worth(s) > median(good) * 3:      # the pack size was probably misread
                s.warnings.append("The pack size looks wrong"); s.counts = False
    mark_low([s for s in out if s.counts], worth)
    out.sort(key=lambda s: (not s.counts, by_unit and not s.unit, worth(s), s.delivery is None, not s.big))      # same price: a known delivery cost goes first, then a well-known shop
    ok = [s for s in out if s.counts]
    res = Stores(title=title, currency=currency, stores=out, by_unit=by_unit)
    if not ok:
        res.message = "No shop with a price that can be trusted was found for this product."
    elif len(ok) == 1:
        res.message = "Only one shop was found, so there is nothing to compare with."
    elif worth(ok[0]) == worth(ok[1]):
        res.winner, res.message = 0, tie(ok[0], ok[1])
        res.saving = worth(ok[-1]) - worth(ok[0])
    else:
        res.winner = 0
        least = min(ok, key=lambda s: s.total)
        res.small = out.index(least) if by_unit and least.total < ok[0].total else None
        res.saving = worth(ok[-1]) - worth(ok[0])
        if not by_unit and worth(ok[0]) < median(map(worth, ok)) * Decimal("0.7"):
            res.message = "This is much cheaper than the other shops. Check the pack size or model on the shop's page before you pay."
        elif ok[0].delivery is None:
            res.message = "Delivery cost isn't shown for the cheapest shop. Check it before you pay."
    res.options = by_size(out)
    if not res.options:
        deals(out)
        res.versions = versions(ok)
    kinds = {z[0] for z in map(size_of, (o.size for o in res.options)) if z}
    if len(kinds) == 1:
        res.more = [u for u in USUAL.get(kinds.pop(), []) if not any(_alike(size_of(u), size_of(o.size)) for o in res.options)]
    asked = size_of(query)
    res.chosen = next((i for i, o in enumerate(res.options) if _alike(size_of(o.size), asked)), None)
    return res


def tie(a: Store, b: Store) -> str:
    if a.delivery is not None and b.delivery is None:
        return f"{b.shop} shows the same price, but not its delivery cost."
    end = " Neither shows its delivery cost." if a.delivery is None else ""
    return f"{a.shop} and {b.shop} cost the same.{end}"


def mark_low(ok: list[Store], worth) -> None:
    """Far below the others: a quarter less than the middle price, or the lowest one is 15% less than the next (with four or more shops)."""
    ok = usual(ok)
    mid = median(map(worth, ok)) if len(ok) >= 3 else None
    for s in ok:
        s.low = bool(mid and worth(s) < mid * Decimal("0.75"))
    if len(ok) >= 4:
        first, second = sorted(ok, key=worth)[:2]
        first.low = first.low or worth(first) < worth(second) * Decimal("0.85")


def deals(group: list[Store]) -> None:
    """Is a claimed discount really a lower price? Compare it with at least three other shops that sell the same size."""
    for s in group:
        best: dict[str, Decimal] = {}
        for o in group:
            if o.counts and o.shop != s.shop:
                best[o.shop] = min(o.price, best.get(o.shop, o.price))
        if not s.counts or s.off < 5 or len(best) < 3:
            continue
        usual = median(best.values())
        below = int((100 * (usual - s.price) / usual).quantize(Decimal(1), ROUND_HALF_UP))
        s.deal = Deal(others=len(best), same=sum(p <= s.price * Decimal("1.05") for p in best.values()), usual=usual, below=max(0, below))


def by_size(out: list[Store]) -> list[Option]:
    """The same shops, one group for each pack size. Inside a group, what you pay decides."""
    groups: list[tuple[tuple, list[Store]]] = []
    pairs: list[tuple[Store, Store]] = []
    for s in out:
        z = size_of(s.size)
        if not z or any("size looks wrong" in w for w in s.warnings):
            continue
        first, s = s, s.model_copy(deep=True)
        pairs.append((first, s))
        if "A different or unknown size" in s.warnings:                     # inside its own group the size is right
            s.warnings.remove("A different or unknown size")
            s.counts = not any(w.startswith(("Out of", "Not new", "Far cheaper", "Sells mainly")) for w in s.warnings)
        home = next((g for z2, g in groups if _alike(z, z2)), None)
        home.append(s) if home is not None else groups.append((z, [s]))
    for _, g in groups:
        deals(g)
    for first, copy in pairs:                                               # the list of all sizes shows the same facts
        first.deal = copy.deal
    return [option(_show(z), g) for z, g in sorted(groups, key=lambda x: (x[0][0], x[0][1]))]


def option(size: str, g: list[Store]) -> Option:
    mark_low([s for s in g if s.counts], lambda s: s.total)
    g.sort(key=lambda s: (not s.counts, s.total, s.delivery is None, not s.big))
    ok = [s for s in g if s.counts]
    o = Option(size=size, stores=g)
    if not ok:
        o.message = "No shop with a price that can be trusted has this size."
    elif len(ok) == 1:
        o.message = f"Only {ok[0].shop} has this size here, so there is nothing to compare with."
    elif ok[0].total == ok[1].total:
        o.winner, o.message = 0, tie(ok[0], ok[1])
    else:
        o.winner = 0
        if ok[0].total < median(s.total for s in ok) * Decimal("0.7"):
            o.message = "This is much cheaper than the other shops. Check the pack size on the shop's page before you pay."
        elif not any(s.known for s in ok):
            o.message = "The shops don't say the pack size. Check it before you pay."
        elif ok[0].delivery is None:
            o.message = "Delivery cost isn't shown for the cheapest shop. Check it before you pay."
    return o


_LOOSE = {"protein", "powder", "supplement", "flavour", "flavor"}
_BUNDLE = re.compile(r"\b(combo|bundle|creatine|shaker|free gift|set of)\b|\+", re.I)


def other_size(title: str, size: str, country: str, owner: bool = True) -> Option:
    """The same product in a size the first list didn't have. One search, and only results that say this size themselves."""
    name = " ".join(re.sub(r"[()\[\],/|]", " ", _SIZE.sub(" ", title)).split())[:100]
    data, want, best = _call({"engine": "google_shopping", "q": f"{name} {size}", "gl": country, "hl": "en"}, owner), size_of(size), {}
    for r in (data.get("shopping_results") or [])[:60]:
        price, t = _money(r.get("extracted_price")), str(r.get("title") or "")[:200]
        words, extra = _words(t), _BUNDLE.search(t)
        if not price or not _alike(size_of(t), want) or fit(f"{name} {size}", t) or (extra and not _BUNDLE.search(name)):
            continue
        if _words(name) - _FILLER - _LOOSE - words:                         # every word of the name has to be there
            continue
        free = re.search(r"\bfree\b", str(r.get("delivery") or ""), re.I) and not re.search(r"\b(over|above|orders? of)\b", str(r.get("delivery")), re.I)
        s = Store(shop=str(r.get("source") or "Unknown shop")[:60], title=t, price=price, delivery=Decimal(0) if free else None, total=price,
                  size=_show(want), known=True, link=on_google(str(r.get("source") or ""), t), token=str(r.get("immersive_product_page_token") or ""))
        s.big, s.abroad = trust.big(s.shop, ""), bool(_IMPORT.search(s.shop))
        if s.shop not in best or s.total < best[s.shop].total:
            best[s.shop] = s
    found = list(best.values())
    if len(usual(found)) >= 3:
        mid = median(s.total for s in usual(found))
        for s in found:
            if s.total < mid * Decimal("0.5"):
                s.warnings.append("Far cheaper than the others. It may be fake or a different size"); s.counts = False
    o = option(_show(want), found)
    if not found:
        o.message = f"No shop was found that sells this product in {_show(want)}."
    return o


def example(token: str = "") -> Found | Stores:
    """A made-up search result, worked out by the same code."""
    d = json.loads(SAMPLE.read_text())
    if token:
        return compare(d["stores"][token], "", "INR", d["query"])
    return Found(query=d["query"], country="in", currency="INR", items=items(d["search"], d["query"]), example=True)
