"""Screenshots in, checked prices out."""
from __future__ import annotations

import io
import threading

from PIL import Image, ImageOps

from . import config, gemini, match, memory, ocr, pricing, proof
from .models import Fee, Offer, RawReading, Result, Shot

Image.MAX_IMAGE_PIXELS = 40_000_000
_one = threading.Semaphore(1)            # reading is heavy; one at a time keeps a small free server alive


class BadImage(ValueError):
    pass


def open_image(data: bytes) -> Image.Image:
    if len(data) > config.MAX_BYTES:
        raise BadImage("Each screenshot must be smaller than 6 MB")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise BadImage("Please use PNG, JPG or WebP screenshots")
        img = ImageOps.exif_transpose(img).convert("RGB")
    except BadImage:
        raise
    except Exception as e:
        raise BadImage("One of the files isn't a readable picture") from e
    if min(img.size) < 150:
        raise BadImage("One of the screenshots is too small to read")
    if max(img.size) > config.MAX_SIDE:
        img.thumbnail((config.MAX_SIDE, config.MAX_SIDE), Image.LANCZOS)
    return img


def png(img: Image.Image) -> bytes:
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def check_all(imgs: list[Image.Image], words: list[list[ocr.Word]], raw: RawReading) -> list[Shot]:
    out = []
    for img, ws, r in zip(imgs, words, raw.shots):
        used: set = set()
        see = lambda a, label: proof.check(img, ws, a, label, used, (r.currency or "INR").upper())
        out.append(Shot(
            shop=r.shop[:60] or "Unknown shop", currency=(r.currency or "INR").upper()[:3], product=r.product,
            price=see(r.price, " ".join(filter(None, [r.product.model, r.product.title[:60]]))),
            delivery=see(r.delivery, "delivery shipping") if r.delivery else None,
            fees=[Fee(label=f.label[:120], amount=see(f.amount, f.label), pay=f.pay) for f in r.fees[:10]],
            offers=[Offer(**o.model_dump(exclude={"amount", "text", "label"}), label=o.label[:160], text=o.text[:400],
                          amount=see(o.amount, f"{o.bank or ''} {o.label}") if o.amount else None) for o in r.offers[:40]]))
    return out


def doubts(shots: list[Shot]) -> list[str]:
    out = []
    for i, s in enumerate(shots):
        for label, a in [("price", s.price), ("delivery", s.delivery), *[(f.label, f.amount) for f in s.fees], *[(o.label, o.amount) for o in s.offers]]:
            if a and a.status == "check":
                out.append(f"Screenshot {i} ({s.shop}): {label} = {a.value}")
    return out


def result(shots: list[Shot], accepted: bool = False, reader: str = "", learned: int = 0) -> Result:
    m = match.compare(shots)
    return Result(shots=shots, match=m, rows=pricing.table(shots, m, accepted), reader=reader, learned=learned)


def run(files: list[bytes], team: bool = False) -> Result:
    if not config.GEMINI_API_KEY:
        raise gemini.ReaderError("Reading new screenshots isn't switched on here. Please try the examples.", 503)
    imgs = [open_image(f) for f in files]
    if not _one.acquire(timeout=60):
        raise gemini.ReaderError("The app is busy. Please try again in a minute.", 503)
    try:
        words = [ocr.read(i) for i in imgs]
        try:
            old = memory.similar([t for w in words for t in memory.offer_lines(w)])
        except gemini.ReaderError:
            raise
        except Exception as e:                       # the memory is a help, never a reason to fail
            print(f"Memory skipped: {type(e).__name__}", flush=True)
            old = []
        pictures = [png(i) for i in imgs]
        if team:
            from . import crew
            raw = crew.run(pictures, old, lambda r: doubts(check_all(imgs, words, r)))
        else:
            raw = gemini.read(pictures, old)
        return result(check_all(imgs, words, raw), reader="CrewAI team" if team else "One AI reader", learned=len(old))
    finally:
        _one.release()
