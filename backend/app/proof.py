"""Find each number the AI model read on the screenshot, using the second reader.

A number is "confirmed" only when both readers agree. Tesseract doesn't know the rupee sign and often reads it as an
extra digit (₹7,000 becomes 27,000). Simply ignoring a first digit would also "confirm" a real 27,000 that the model
misread as 7,000. So the picture is checked too: the first shape must really be a rupee sign, and the number of
digit shapes must fit.
"""
from __future__ import annotations

import re
from decimal import Decimal

import cv2
import numpy as np
from PIL import Image

from . import ocr
from .models import Amount, RawAmount

STOP = {"off", "on", "the", "with", "for", "and", "you", "get", "fee", "card", "offer", "credit", "debit", "bank", "apply"}


def targets(value: Decimal) -> set[str]:
    """How the digits of a value can be written: 1299 as 1299 or 1299.00, 47.5 as 47.50"""
    whole, cents = int(value), f"{value:.2f}"[-2:]
    return {str(whole), f"{whole}{cents}"} if cents == "00" else {f"{whole}{cents}"}


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def glyphs(img: Image.Image, box) -> list[np.ndarray]:
    """Cut a number into its shapes, left to right. Commas, dots and dashes are left out because they are short.
    It also looks a little to the left: Tesseract sometimes loses the first digit (₹91,900 read as 1,900)."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    left = max(0, x0 - 2 - int(1.6 * (y1 - y0)))
    crop = img.crop((left, max(0, y0 - 2), x1 + 2, y1 + 2)).convert("L")
    crop = crop.resize((crop.width * 6, crop.height * 6), Image.BICUBIC)
    a = np.asarray(crop, dtype=float)
    if a.size == 0 or a.max() - a.min() < 40:
        return []
    paper = np.median(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]))
    ink = np.abs(a - paper) > np.abs(a - paper).max() * .5
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
    parts = sorted((stats[i] for i in range(1, n) if stats[i][4] > 30), key=lambda c: c[0])
    tall = max((c[3] for c in parts), default=0)
    out, right = [], -1
    for x, y, w, h, _ in parts:
        if h < .62 * tall or w < .14 * h:                  # short marks, or a thin border line
            continue
        if x + w / 2 < right:                              # a piece inside the shape before it
            continue
        out.append((x, x + w, ink[y:y + h, x:x + w]))
        right = x + w
    start = (x0 - left) * 6 - 8                             # keep a shape on the left only if it touches the number
    first = next((i for i, (a, _, _) in enumerate(out) if a >= start), 0)
    short = [(x, x + w) for x, y, w, h, _ in parts if h < .5 * tall]
    while first > 0:
        a, b = out[first - 1][1], out[first][0]
        comma = any(a - 6 <= p and q <= b + 6 for p, q in short)
        if b - a > (.95 if comma else .42) * tall:
            break
        first -= 1
    return [g for _, _, g in out[first:]]


def is_rupee(g: np.ndarray) -> bool:
    """₹ has two wide bars near the top and only a thin leg at the bottom. No digit looks like that."""
    h, w = g.shape
    if h < 20 or w < .5 * h or w > .95 * h:
        return False
    fill = g.mean(axis=1)
    top, second = fill[:max(1, int(h * .15))].max(), fill[int(h * .2):int(h * .45)].max()
    gap = fill[int(h * .08):int(h * .34)].min()
    bottom = g[int(h * .9):].any(axis=0).mean()
    return top > .62 and second > .5 and gap < min(top, second) - .12 and bottom < .68


def is_plus(g: np.ndarray) -> bool:
    h, w = g.shape
    return .7 < w / h < 1.4 and g[int(h * .4):int(h * .6)].mean(axis=1).max() > .85 and g[:int(h * .25)].mean() < .4 and g[int(h * .75):].mean() < .4


def agrees(img: Image.Image, box, digits: str, want: set[str], signed: bool, rupees: bool) -> bool:
    """Do the digits Tesseract read, and the shapes in the picture, both fit the number the AI model gave?"""
    exact, extra = digits in want, len(digits) > 1 and digits[1:] in want
    if not (exact or extra):
        return False
    g = glyphs(img, box)
    if len(g) > 1 and is_plus(g[0]):                       # the plus in "+₹299"
        g = g[1:]
    if rupees:                                             # a card logo can touch the sign: start at the sign itself
        g = g[next((i for i, x in enumerate(g[:3]) if is_rupee(x)), 0):]
    if rupees and g and is_rupee(g[0]):
        return len(g) - 1 == len(digits) - (0 if exact else 1)
    if exact and signed:                                   # "$1,299": the sign itself was read, so it isn't hiding in the digits
        return len(g) <= len(digits) + 1 or not g
    if not exact:
        return False
    if rupees:                                             # a small raised ₹ is often cut off: fine if the digits all fit
        even = g and min(len(x) for x in g) > .86 * max(len(x) for x in g)      # digits are all as tall; a % sign's circle isn't
        return bool(even) and len(g) == len(digits) and len(digits) > 2
    return len(g) == len(digits) + 1                       # a sign is there but wasn't read


def candidates(img: Image.Image, words: list[ocr.Word], value: Decimal, currency: str = "INR") -> list[ocr.Word]:
    want, found = targets(value), []
    for line in ocr.rows(words):
        for i, w in enumerate(line):
            if not re.search(r"\d", w.text):
                continue
            tries, nxt = [[w]], line[i + 1] if i + 1 < len(line) else None
            if nxt and re.fullmatch(r"\D{0,2}[\d.,]+", w.text) and re.fullmatch(r"[.,]?\d[\d.,]*\D{0,3}", nxt.text) and nxt.x0 - w.x1 < 0.9 * (w.y1 - w.y0):
                tries.append([w, nxt])                       # "1,60" "990" split in two
            for g in tries:
                text = "".join(x.text for x in g)
                if re.search(r"\d\s*%", text) and "," not in text:
                    continue                                    # a percentage, not money
                box = (g[0].x0, min(x.y0 for x in g), g[-1].x1, max(x.y1 for x in g))
                close = [x.text for x in (line[i - 1] if i else None, line[i + len(g)] if i + len(g) < len(line) else None) if x]
                signed = bool(re.search(r"[$€£₹¥]|\bRs\b", " ".join([text, *close])))
                cents = re.search(r"[.,]\d\d\D*$", text) is not None        # "1.00" is one, "100" is a hundred
                fits = {t for t in want if cents == (len(t) > len(str(int(value))))}
                if agrees(img, box, _digits(text), fits, signed, currency == "INR"):
                    found.append(ocr.Word(text, *box, w.line))
    return found


def _score(c: ocr.Word, words: list[ocr.Word], label: str, hint) -> float:
    """Lower is better: how far the words of the label are from the number, and how far it is from the model's box."""
    tokens = [t for t in re.findall(r"[a-z]{2,}", label.lower()) if t not in STOP]
    size, cx, cy = max(8.0, c.y1 - c.y0), (c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2
    score = 0.0
    if tokens:
        near = []
        for t in dict.fromkeys(tokens):
            ds = [abs(min(max(cx, w.x0), w.x1) - cx) * .35 + abs((w.y0 + w.y1) / 2 - cy) for w in words if t in w.text.lower()]
            near.append(min(min(ds) / size, 20) if ds else 20)
        score += sum(near) / len(near)
    if hint:
        score += min((abs((hint[0] + hint[2]) / 2 - cx) + abs((hint[1] + hint[3]) / 2 - cy)) / size, 30)
    return score


def check(img: Image.Image, words: list[ocr.Word], raw: RawAmount | None, label: str = "", used: set | None = None,
          currency: str = "INR") -> Amount:
    """Turn one number from the model into a checked Amount with its place on the screenshot."""
    if raw is None or raw.value is None:
        return Amount(text=(raw.text if raw else "")[:400], why="The number couldn't be read")
    value, used = Decimal(str(raw.value)).quantize(Decimal("0.01")), used if used is not None else set()
    b, hint = raw.box_2d, None
    if b and len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
        hint = (b[1] / 1000 * img.width, b[0] / 1000 * img.height, b[3] / 1000 * img.width, b[2] / 1000 * img.height)
    frac = lambda x: [round(max(0, min(1, v)), 4) for v in (x[0] / img.width, x[1] / img.height, x[2] / img.width, x[3] / img.height)]
    if value == 0:                                   # "FREE delivery": the word is the proof
        free = [w for w in words if re.search(r"free", w.text, re.I)]
        if free:
            w = min(free, key=lambda w: _score(w, words, label + " " + raw.text, hint))
            return Amount(value=value, text=raw.text[:400], box=frac((w.x0, w.y0, w.x1, w.y1)), status="confirmed", why="Found by both readers")
        return Amount(value=value, text=raw.text[:400], box=frac(hint) if hint else None, why="The second reader didn't find the word 'free'")

    def pick(found):
        found = [c for c in found if not any(a <= (c.x0 + c.x1) / 2 <= b and t <= (c.y0 + c.y1) / 2 <= d for a, t, b, d in used)]
        return min(found, key=lambda c: _score(c, words, label + " " + raw.text, hint)) if found else None

    best = pick(candidates(img, words, value, currency))

    def away(c):                                     # the same amount in the next card or lower down is not this one
        dx, dy = abs((c.x0 + c.x1) / 2 - (hint[0] + hint[2]) / 2), abs((c.y0 + c.y1) / 2 - (hint[1] + hint[3]) / 2)
        return dy > .12 * img.height or dx > 1.2 * (hint[2] - hint[0]) + .02 * img.width

    far = best and hint and away(best)
    if (best is None or far) and hint:               # look again, closer, where the model says the number is
        w, h = hint[2] - hint[0], hint[3] - hint[1]
        zoom = (hint[0] - .4 * w - 12, hint[1] - .8 * h - 8, hint[2] + .4 * w + 12, hint[3] + .8 * h + 8)
        best = pick(candidates(img, ocr.read_region(img, zoom), value, currency))      # nothing there: never prove it with another card
    if best is None:                                 # or around its label
        for t in [t for t in re.findall(r"[A-Za-z]{3,}", label) if t.lower() not in STOP][:3]:
            for w in [w for w in words if t.lower() in w.text.lower()][:4]:
                s = max(14, w.y1 - w.y0)
                best = best or pick(candidates(img, ocr.read_region(img, (w.x0 - 9 * s, w.y0 - 3 * s, w.x1 + 9 * s, w.y1 + 3 * s)), value, currency))
            if best:
                break
    if best is None and not hint:                    # or at any word that looks like a badly read price
        odd = [w for w in words if re.search(r"[$€£₹%<*\d]", w.text) and w.y1 - w.y0 >= 11 and len(w.text) <= 12]
        for w in [*sorted(odd, key=lambda w: _score(w, words, label + " " + raw.text, hint))[:5], *sorted(odd, key=lambda w: w.y0 - w.y1)[:4]]:
            s = w.y1 - w.y0
            best = pick(candidates(img, ocr.read_region(img, (w.x0 - 2.5 * s, w.y0 - .3 * s, w.x1 + 3.5 * s, w.y1 + .3 * s), True), value, currency))
            if best:
                break
    if best is None:
        return Amount(value=value, text=raw.text[:400], box=frac(hint) if hint else None, why="The second reader couldn't find this number")
    used.add((best.x0, best.y0, best.x1, best.y1))
    pad = 3
    return Amount(value=value, text=raw.text[:400], box=frac((best.x0 - pad, best.y0 - pad, best.x1 + pad, best.y1 + pad)),
                  status="confirmed", why="Found by both readers")
