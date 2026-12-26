"""What the app learned: corrected offers in PostgreSQL + pgvector, found again by meaning (RAG).

Only the offer's own words and the corrected meaning are saved. Never the screenshot, never who sent it.
A correction is used only after the owner approves it, so a stranger can't teach the app something wrong.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

from . import config, gemini
from .ocr import Word, lines

CLOSE = 0.60            # cosine similarity needed before an old correction is shown to the reader
_ready = False
OFFER = re.compile(r"off\b|back|cash|coupon|card|upi|emi|exchange|reward|points|save|instant|bank", re.I)
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+|(?:\d[\s-]?){9,}")


def on() -> bool:
    return bool(config.DATABASE_URL)


def _db():
    import psycopg
    global _ready
    c = psycopg.connect(config.DATABASE_URL, connect_timeout=10, autocommit=True)
    if not _ready:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        c.execute("""CREATE TABLE IF NOT EXISTS corrections (id serial PRIMARY KEY, text varchar(200) NOT NULL,
                     answer jsonb NOT NULL, embedder text NOT NULL, embedding vector(768) NOT NULL,
                     approved boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now(),
                     UNIQUE (text, answer))""")
        _ready = True
    return c


def _simple(text: str) -> list[float]:
    """A tiny embedding for when there is no Gemini key: letter groups hashed into 768 numbers. Catches similar
    spelling ("Incl. cashback" / "Includes cashback"), not similar meaning."""
    v, t = [0.0] * 768, f" {re.sub(r'[^a-z ]+', ' ', text.lower())} "
    for n in (3, 4):
        for i in range(len(t) - n + 1):
            v[int(hashlib.md5(t[i:i + n].encode()).hexdigest()[:8], 16) % 768] += 1
    return v


def embed(texts: list[str], task: str) -> tuple[str, list[list[float]]]:
    name = config.GEMINI_EMBED_MODEL if config.GEMINI_API_KEY else "simple"
    vecs = gemini.embed(texts, task) if config.GEMINI_API_KEY else [_simple(t) for t in texts]
    out = []
    for v in vecs:
        size = math.sqrt(sum(x * x for x in v)) or 1
        out.append([x / size for x in v])
    return name, out


def clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()[:200]
    if len(text) < 4 or not re.search(r"[A-Za-z]{3}", text):
        raise ValueError("The offer text is too short")
    if PRIVATE.search(text):
        raise ValueError("Please remove phone numbers, emails and long numbers first")
    return text


def add(text: str, answer: dict) -> None:
    text = clean(text)
    name, (v,) = embed([text], "RETRIEVAL_DOCUMENT")
    with _db() as c:
        if c.execute("SELECT count(*) FROM corrections WHERE NOT approved").fetchone()[0] >= 500:
            raise ValueError("Too many corrections are waiting. Please try later")
        c.execute("INSERT INTO corrections (text, answer, embedder, embedding) VALUES (%s, %s, %s, %s::vector) ON CONFLICT DO NOTHING",
                  (text, json.dumps(answer, sort_keys=True), name, str(v)))


def offer_lines(words: list[Word]) -> list[str]:
    """Lines on the screenshots that look like offers, found by the second reader before the AI model is asked."""
    out = []
    for line in lines(words):
        t = " ".join(w.text for w in line)
        if OFFER.search(t) and len(re.findall(r"[A-Za-z]", t)) >= 5 and not PRIVATE.search(t):
            out.append(t[:200])
    return list(dict.fromkeys(out))[:16]


def similar(texts: list[str], limit: int = 5) -> list[dict]:
    """Approved corrections with a meaning close to any of these lines, best first."""
    if not texts or not on():
        return []
    with _db() as c:
        if not c.execute("SELECT 1 FROM corrections WHERE approved LIMIT 1").fetchone():
            return []
        name, vecs = embed(texts, "RETRIEVAL_QUERY")
        best: dict[int, dict] = {}
        for v in vecs:
            for i, t, a, s in c.execute("""SELECT id, text, answer, 1 - (embedding <=> %s::vector) FROM corrections
                    WHERE approved AND embedder = %s ORDER BY embedding <=> %s::vector LIMIT 2""", (str(v), name, str(v))):
                if s >= CLOSE and s > best.get(i, {"score": 0})["score"]:
                    best[i] = {"id": i, "text": t, "answer": a, "score": round(float(s), 3)}
    return sorted(best.values(), key=lambda x: -x["score"])[:limit]


def waiting() -> list[dict]:
    with _db() as c:
        return [{"id": i, "text": t, "answer": a, "approved": ok} for i, t, a, ok in
                c.execute("SELECT id, text, answer, approved FROM corrections ORDER BY approved, id DESC LIMIT 200")]


def decide(cid: int, approve: bool) -> bool:
    with _db() as c:
        q = "UPDATE corrections SET approved = true WHERE id = %s" if approve else "DELETE FROM corrections WHERE id = %s"
        return c.execute(q, (cid,)).rowcount == 1
