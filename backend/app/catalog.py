"""The app's own product search engine. It finds the product; SerpApi then finds today's prices.

Two searches run side by side and their answers are merged:
  by words    -> plain Python (BM25), with help for typing mistakes. Works for everyone, with no AI.
  by meaning  -> Gemini embeddings in PostgreSQL + pgvector. "something for flakes in my hair" finds dandruff shampoo.

The list is catalog.txt plus the products the owner adds. It holds names and everyday words, never prices.
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import Counter, OrderedDict
from datetime import date
from difflib import get_close_matches
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel

from . import config, gemini, memory
from .find import _SIZE

FILE = Path(__file__).parent / "catalog.txt"
CLOSE, NEAR = 0.62, 0.05        # how alike two meanings must be, and how far behind the best one a result may be
SURE = 0.5                      # how much of the search the words must explain
log = logging.getLogger("catalog")

# Google's free plan can't be offered to visitors here (EEA, Switzerland, UK), so they get the search by words
NO_FREE_AI = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO CH GB "
                 "AX GP MQ GF RE YT MF SJ GI GG JE IM".split())


def ai_for(country: Optional[str]) -> bool:
    """Only when we know where the visitor is, and the free plan is allowed there."""
    c = (country or "").upper()
    return bool(re.fullmatch(r"[A-Z]{2}", c)) and c not in NO_FREE_AI | {"XX"}


class Product(BaseModel):
    name: str
    kind: str
    words: str = ""
    everywhere: bool = False            # sold all over the world, not mainly in India
    own: Optional[int] = None           # the owner's own additions have a number

    @property
    def text(self) -> str:
        """What the embedding model reads."""
        return f"{self.name}. {self.kind}. Also called or used for: {self.words}"[:500]


class Hit(BaseModel):
    name: str
    kind: str
    by: Literal["words", "meaning", "both"]
    score: float


class Hits(BaseModel):
    query: str
    size: str = ""                      # "1 kg", if the search says it: it is added to the chosen product
    items: list[Hit] = []
    direct: bool = True                 # nothing to choose from: search the shops for exactly this
    meaning: bool = False               # was the search by meaning used?


def read_file() -> list[Product]:
    out, kind, words, everywhere = [], "", "", False
    for line in FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("="):
            kind, words, where = (x.strip() for x in line[1:].split("|"))
            everywhere = where == "all"
        elif line and not line.startswith("#"):
            out.append(Product(name=line, kind=kind, words=words, everywhere=everywhere))
    return out


BASE = read_file()

# ---- by words

_PRICE = re.compile(r"\b(?:under|below|within|upto|up to|less than|max|around|budget)\s*(?:rs\.?|inr|₹|\$|£)?\s*\d[\d,]*\s*k?\b|(?:rs\.?|inr|₹|\$|£)\s*\d[\d,]*", re.I)
_STOP = set("a an the for with and or of in on to my me i is it want need buy best good cheap cheapest cheaper price online new some something "
            "please find show give which what that can use used very under any get one from am have has".split())


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", text.lower()))
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words if w not in _STOP]


def core(query: str) -> list[str]:
    """The words that name the product: no size, no budget, no small talk."""
    return tokens(_SIZE.sub(" ", _PRICE.sub(" ", query)))


class Index:
    """BM25 over three fields. A word in the product's name counts most."""

    def __init__(self, products: list[Product]):
        self.products, self.docs = products, []
        for p in products:
            c: Counter = Counter()
            for text, weight in ((p.name, 3), (p.kind, 2), (p.words, 1)):
                for t in set(tokens(text)):
                    c[t] += weight
            self.docs.append(c)
        seen = Counter(t for d in self.docs for t in d)
        n = len(self.docs) or 1
        self.idf = {t: math.log(1 + (n - k + .5) / (k + .5)) for t, k in seen.items()}
        self.rare = math.log(1 + (n + .5) / .5)                 # a word we have never seen
        self.mean = sum(sum(d.values()) for d in self.docs) / n
        self.names = [set(tokens(p.name)) for p in products]
        self.kinds = [set(tokens(p.kind)) for p in products]
        self.common = [set(tokens(f"{p.kind} {p.words}")) for p in products]

    def expand(self, word: str, typing: bool) -> dict[str, float]:
        """The word itself, or what it probably was: 'airdop' while typing, 'protien' after a slip."""
        if word in self.idf and not typing:
            return {word: 1}
        out = {t: .9 for t in self.idf if typing and len(word) > 1 and t.startswith(word)}
        if word in self.idf:
            out[word] = 1
        if not out and len(word) > 3 and not any(ch.isdigit() for ch in word):
            out = {t: .75 for t in get_close_matches(word, self.idf, 2, .78)}
        return out

    def search(self, words: list[str], typing: bool = False) -> list[tuple[int, float, float]]:
        """(product, score, how much of the search it explains), best first."""
        if not words:
            return []
        ways = [self.expand(w, typing and k == len(words) - 1) for k, w in enumerate(words)]
        cost = [max((self.idf[t] for t in way), default=self.rare) for way in ways]
        out = []
        for i, d in enumerate(self.docs):
            size, score, told = .4 + .6 * sum(d.values()) / self.mean, 0.0, 0.0
            for way, c in zip(ways, cost):
                best = max(((self.idf[t] * d[t] * 2.2 / (d[t] + 1.2 * size) * f, f) for t, f in way.items() if t in d), default=(0, 0))
                score, told = score + best[0], told + c * best[1]
            if score and any(set(way) & self.kinds[i] for way in ways):
                score *= 1.4                                        # 'laptop' means a laptop before a laptop bag
            if score:
                out.append((i, score, told / sum(cost)))
        return sorted(out, key=lambda x: -x[1])


_lock = threading.Lock()
_index: dict = {"at": 0.0, "index": Index(BASE)}


def index() -> Index:
    """The file's products and the owner's. The owner's list is read again every five minutes."""
    if memory.on() and time.monotonic() - _index["at"] > 300 or not _index["at"]:
        _index["at"] = time.monotonic()
        try:
            _index["index"] = Index(BASE + (own() if memory.on() else []))
        except Exception as e:                                      # the search must work without the database
            log.warning("own products not read: %s", type(e).__name__)
    return _index["index"]


# ---- by meaning

_ready = False


def _db():
    global _ready
    c = memory._db()
    if not _ready:
        c.execute("CREATE TABLE IF NOT EXISTS own_products (id serial PRIMARY KEY, name varchar(100) UNIQUE NOT NULL, kind varchar(60) NOT NULL, words varchar(200) NOT NULL DEFAULT '')")
        c.execute("CREATE TABLE IF NOT EXISTS product_vectors (text varchar(500) NOT NULL, embedder text NOT NULL, embedding vector(768) NOT NULL, PRIMARY KEY (text, embedder))")
        _ready = True
    return c


def _unit(v: list[float]) -> str:
    size = math.sqrt(sum(x * x for x in v)) or 1
    return str([x / size for x in v])


def build(wait: float = 30) -> int:
    """Embed the products that have no vector yet. In small groups with pauses, because the free plan has a limit per minute."""
    if not (memory.on() and config.GEMINI_API_KEY):
        return 0
    done, tries = 0, 0
    with _db() as c:
        have = {t for t, in c.execute("SELECT text FROM product_vectors WHERE embedder = %s", (config.GEMINI_EMBED_MODEL,))}
    todo = [p.text for p in index().products if p.text not in have]
    while todo and tries < 5:
        part = todo[:40]
        try:
            vecs = gemini.embed(part, "RETRIEVAL_DOCUMENT", count=False)
        except gemini.ReaderError as e:
            tries += 1
            log.warning("products not embedded yet: %s", e)
            time.sleep(wait * 2)
            continue
        with _db() as c:
            for t, v in zip(part, vecs):
                c.execute("INSERT INTO product_vectors VALUES (%s, %s, %s::vector) ON CONFLICT DO NOTHING", (t, config.GEMINI_EMBED_MODEL, _unit(v)))
        done, todo = done + len(part), todo[40:]
        if todo:
            time.sleep(wait)
    return done


def start() -> None:
    def job():
        try:
            build()
        except Exception as e:
            log.warning("products not embedded: %s", type(e).__name__)
    if memory.on() and config.GEMINI_API_KEY:
        threading.Thread(target=job, daemon=True).start()


_used = {"day": date.today(), "n": 0}
_cache: OrderedDict[str, str] = OrderedDict()                       # the same search asks Gemini once


def _vector(query: str) -> Optional[str]:
    key = " ".join(query.lower().split())
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        if _used["day"] != date.today():
            _used.update(day=date.today(), n=0)
        if _used["n"] >= config.MEANING_LIMIT:
            return None
        _used["n"] += 1
    v = _unit(gemini.embed([query], "RETRIEVAL_QUERY", count=False, timeout=8)[0])
    with _lock:
        _cache[key] = v
        while len(_cache) > 500:
            _cache.popitem(last=False)
    return v


def by_meaning(query: str, everywhere: bool) -> Optional[list[tuple[int, float]]]:
    """(product, likeness), best first. None when the search by meaning isn't available right now."""
    if not (memory.on() and config.GEMINI_API_KEY):
        return None
    ix = index()
    place = {p.text: i for i, p in enumerate(ix.products) if p.everywhere or not everywhere}
    try:
        v = _vector(query)
        if v is None:
            return None
        with _db() as c:
            rows = c.execute("""SELECT text, 1 - (embedding <=> %s::vector) FROM product_vectors
                                WHERE embedder = %s ORDER BY embedding <=> %s::vector LIMIT 60""", (v, config.GEMINI_EMBED_MODEL, v)).fetchall()
    except Exception as e:                                          # the search by words still answers
        log.warning("search by meaning failed: %s", type(e).__name__)
        return None
    return [(place[t], float(s)) for t, s in rows if t in place]


# ---- both together

def search(query: str, country: str = "in", ai: bool = False, typing: bool = False, most: int = 8) -> Hits:
    query = " ".join(query.split())[:120]
    ix, words, abroad = index(), core(query), country != "in"
    size = _SIZE.search(query)
    out = Hits(query=query, size=size[0] if size else "")
    ok = lambda i: ix.products[i].everywhere or not abroad
    found = [(i, s, told) for i, s, told in ix.search(words, typing) if ok(i) and told >= SURE]
    exact = [i for i, *_ in found if set(words) <= ix.names[i]]
    if typing:
        out.items = [Hit(name=ix.products[i].name, kind=ix.products[i].kind, by="words", score=round(told, 3)) for i, _, told in found[:most]]
        return out
    if known(words, exact, ix):                                     # a full product name: nothing to help with, and no AI needed
        return out

    likes = by_meaning(query, abroad) if ai and words else None
    out.meaning = likes is not None
    top = likes[0][1] if likes else 0
    near = [(i, s) for i, s in likes or [] if s >= max(CLOSE, top - NEAR)]
    score: dict[int, float] = {}
    for ranks in ([i for i, *_ in found], [i for i, _ in near]):    # reciprocal rank fusion: being high in either list is enough
        for k, i in enumerate(ranks):
            score[i] = score.get(i, 0) + 1 / (10 + k)
    w, m = {i: told for i, _, told in found}, dict(near)
    for i in sorted(score, key=lambda i: -score[i])[:most]:
        by = "both" if i in w and i in m else "words" if i in w else "meaning"
        out.items.append(Hit(name=ix.products[i].name, kind=ix.products[i].kind, by=by, score=round(m.get(i, w.get(i, 0)), 3)))
    out.direct = not out.items
    return out


def known(words: list[str], exact: list[int], ix: Index) -> bool:
    """Does the search already name one product? 'boAt Airdopes 141' does. 'airdopes' and 'gym powder' don't."""
    if not words:
        return True
    if any(set(words) == ix.names[i] for i in exact):
        return True
    if len(exact) == 1 and len(words) > 1 and any(not w.isdigit() for w in set(words) - ix.common[exact[0]]):
        return True                                                         # it says a brand, not only 'washing powder'
    models = {w for w in words if any(ch.isdigit() for ch in w)}            # a model number we don't have, like iPhone 21
    return bool(models) and not any(models <= n and (len(words) == len(models) or n & set(words) - models) for n in ix.names)


# ---- the owner's products

def own() -> list[Product]:
    with _db() as c:
        return [Product(own=i, name=n, kind=k, words=w, everywhere=True) for i, n, k, w in c.execute("SELECT id, name, kind, words FROM own_products ORDER BY id DESC LIMIT 1000")]


def add(name: str, kind: str, words: str) -> None:
    name, kind, words = (" ".join(x.split()) for x in (name, kind, words))
    if any(p.name.lower() == name.lower() for p in index().products):
        raise ValueError("This product is already on the list")
    with _db() as c:
        c.execute("INSERT INTO own_products (name, kind, words) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (name, kind, words))
    _index["at"] = 0
    start()


def remove(pid: int) -> bool:
    with _db() as c:
        done = c.execute("DELETE FROM own_products WHERE id = %s", (pid,)).rowcount == 1
    _index["at"] = 0
    return done
