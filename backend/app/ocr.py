"""The second reader: Tesseract. It doesn't understand the page, but it knows exactly where every word is."""
from __future__ import annotations

import csv
import io
import subprocess
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    line: tuple


def _run(img: Image.Image, scale: float, psm: int, tag: str = "", dx: float = 0, dy: float = 0) -> list[Word]:
    big = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    big.save(buf, "PNG", compress_level=1)
    out = subprocess.run(["tesseract", "stdin", "-", "-l", "eng", "--psm", str(psm), "tsv"], input=buf.getvalue(),
                         capture_output=True, timeout=90, env={"OMP_THREAD_LIMIT": "1", "PATH": "/usr/bin:/usr/local/bin"})
    words = []
    for r in csv.DictReader(io.StringIO(out.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        t = (r.get("text") or "").strip()
        if not t or float(r["conf"]) < 15:
            continue
        x, y, w, h = (int(r[c]) / scale for c in ("left", "top", "width", "height"))
        words.append(Word(t, x + dx, y + dy, x + w + dx, y + h + dy, (tag, r["block_num"], r["par_num"], r["line_num"])))
    return words


def read(img: Image.Image) -> list[Word]:
    """The whole screenshot, twice: enlarged for small print, and smaller because large bold prices are read better there."""
    grey, size = ImageOps.grayscale(img), img.width * img.height
    return _run(grey, 2 if size < 4_500_000 else 1.5, 11, "large") + _run(grey, 1 if size < 2_000_000 else .7, 11, "small")


def read_region(img: Image.Image, box: tuple[float, float, float, float], quick: bool = False) -> list[Word]:
    """A closer look at one place: enlarged, better contrast, and turned dark-on-light if needed."""
    x0, y0, x1, y1 = (max(0, int(box[0])), max(0, int(box[1])), min(img.width, int(box[2])), min(img.height, int(box[3])))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return []
    crop = ImageOps.autocontrast(ImageOps.grayscale(img.crop((x0, y0, x1, y1))))
    if np.asarray(crop).mean() < 110:
        crop = ImageOps.invert(crop)
    crop = ImageOps.expand(crop, 12, fill=int(np.median(np.asarray(crop))))
    dx, dy = x0 - 12, y0 - 12
    out = _run(crop, 2, 11, "zoom2", dx, dy) + _run(crop, 3, 7 if quick else 6, "zoom3", dx, dy)
    return out if quick else out + _run(crop, 4, 11, "zoom4", dx, dy)


def lines(words: list[Word]) -> list[list[Word]]:
    out: dict[tuple, list[Word]] = {}
    for w in words:
        out.setdefault(w.line, []).append(w)
    return [sorted(v, key=lambda w: w.x0) for v in out.values()]


def rows(words: list[Word]) -> list[list[Word]]:
    """Words that sit side by side, even when Tesseract put them in different lines."""
    out: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.y0 + w.y1) / 2):
        mid = (w.y0 + w.y1) / 2
        home = next((r for r in reversed(out[-8:]) if abs((r[-1].y0 + r[-1].y1) / 2 - mid) < .4 * min(w.y1 - w.y0, r[-1].y1 - r[-1].y0)
                     and (r[-1].line[0] == w.line[0])), None)
        if home is None:
            out.append([w])
        else:
            home.append(w)
    return [sorted(r, key=lambda w: w.x0) for r in out]
