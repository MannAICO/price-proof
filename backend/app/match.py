"""Are these the same product? Comparing prices of two different things is worse than giving no answer."""
import re

from .models import Match, RawProduct, Shot

NAMES = {"brand": "brand", "model": "model", "storage": "storage", "ram": "memory", "size": "size", "colour": "colour"}


def _norm(v: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (v or "").lower())


def _differs(field: str, a: str, b: str) -> bool:
    x, y = _norm(a), _norm(b)
    if x == y:
        return False
    if field == "colour":
        return not (x in y or y in x)
    if field == "model":                       # "MacBook Air M5" and "Air M5" are fine; "18 Pro" and "18 Pro Max" are not
        ta, tb = set(re.findall(r"[a-z0-9]+", a.lower())), set(re.findall(r"[a-z0-9]+", b.lower()))
        special = {"pro", "max", "plus", "mini", "ultra", "lite", "air", "se", "fe", "edge", "neo", "prime", "fold", "flip"}
        odd = ta ^ tb
        return not ta & tb or bool(odd & special) or any(any(c.isdigit() for c in t) for t in odd)
    return True


def compare(shots: list[Shot]) -> Match:
    if len(shots) < 2:
        return Match(verdict="same", reasons=[])
    first: RawProduct = shots[0].product
    different, colour, missing = [], [], []
    for s in shots[1:]:
        for f, name in NAMES.items():
            a, b = getattr(first, f), getattr(s.product, f)
            if a and b and _differs(f, a, b):
                (colour if f == "colour" else different).append(f"The {name} is different: {a} on {shots[0].shop}, {b} on {s.shop}")
            elif (a or b) and not (a and b) and f in ("model", "storage"):
                missing.append(f"The {name} is only shown on {shots[0].shop if a else s.shop}")
        if not first.model and not s.product.model:
            missing.append("Neither screenshot shows a model name")
    if different:
        return Match(verdict="different", reasons=different + colour)
    if missing:
        return Match(verdict="unsure", reasons=missing + colour)
    return Match(verdict="colour", reasons=colour) if colour else Match(verdict="same")
