"""The maths. Plain code on purpose: the AI model reads, it never calculates."""
from __future__ import annotations

import re
from decimal import Decimal

from .models import Line, Match, Offer, Row, Shot, Total

D0 = Decimal(0)
LABEL = {"upi": "UPI", "credit_card": "credit card", "debit_card": "debit card", "cash_on_delivery": "Cash on delivery",
         "emi": "EMI", "wallet": "wallet"}


def bank_key(name: str | None) -> str:
    return re.sub(r"\b(bank|credit|debit|card|cards)\b|[^a-z0-9]", "", (name or "").lower())


def options(shots: list[Shot]) -> list[tuple[str, str, str, str]]:
    """Every way of paying worth a row: (key, label, method, bank). No offer = 'any other way'."""
    out = [("any", "Any way, no special offer", "any", "")]
    india = any(s.currency == "INR" for s in shots)
    seen = {(o.pay, bank_key(o.bank)): o.bank or "" for s in shots for o in s.offers if o.kind != "exchange" and o.pay not in ("any", "emi")}
    methods = {p for p, _ in seen} | {f.pay for s in shots for f in s.fees}
    if india or "upi" in methods:
        out.append(("upi", "UPI", "upi", ""))
    if "cash_on_delivery" in methods:
        out.append(("cash_on_delivery", "Cash on delivery", "cash_on_delivery", ""))
    for (pay, key), name in seen.items():
        if pay in ("upi", "cash_on_delivery"):
            continue
        out.append((f"{pay}:{key}", f"{name} {LABEL[pay]}".strip() if name else f"Any {LABEL[pay]}", pay, key))
    return out


def saving(o: Offer, price: Decimal) -> tuple[Decimal | None, str]:
    """How much an offer takes off, or why it can't be used."""
    if o.min_spend and price < o.min_spend:
        return None, f"needs a spend of at least {o.min_spend:,.0f}"
    if o.amount and o.amount.value is not None:
        if o.up_to:
            return None, "it only says 'up to', so the real amount isn't known"
        return min(o.amount.value, price), ""
    if o.percent:
        if o.up_to:
            return None, f"it only says 'up to {o.percent.normalize():f}%', so the real amount isn't known"
        v = (price * o.percent / 100).quantize(Decimal("0.01"))
        return (min(v, o.cap) if o.cap else v), ""
    return None, "the amount isn't shown"


def fits(o: Offer, method: str, bank: str) -> str:
    """'' if this way of paying can use the offer, otherwise the reason."""
    if o.kind == "exchange":
        return "you need an old item to give in exchange"
    if o.pay == "any" and not o.bank:
        return ""
    if o.pay == "emi":
        return "it needs EMI"
    need = f"{o.bank or ''} {LABEL.get(o.pay, '')}".strip()
    if o.pay not in ("any", method):
        return "you aren't paying this way" if need.lower() in o.label.lower() else f"it needs {need}"
    if not o.bank or bank_key(o.bank) == bank:
        return ""
    return "it's for another card" if need.lower() in o.label.lower() else f"it needs {need}"


def total(i: int, s: Shot, method: str, bank: str) -> Total:
    if s.price.value is None:
        return Total(shot=i, total=None, notes=["The price couldn't be read"])
    price = s.price.value
    t = Total(shot=i, total=price, lines=[Line(label="Price", value=price, status=s.price.status, ref=f"{i}.price")])
    if s.delivery is None or s.delivery.value is None:
        t.notes.append("Delivery isn't shown on this screenshot")
    else:
        t.lines.append(Line(label="Delivery", value=s.delivery.value, status=s.delivery.status, ref=f"{i}.delivery"))
    for k, f in enumerate(s.fees):
        if f.pay in ("any", method):
            if f.amount.value is None:
                t.notes.append(f"{f.label}: the amount couldn't be read")
            else:
                t.lines.append(Line(label=f.label, value=f.amount.value, status=f.amount.status, ref=f"{i}.fees.{k}"))
    best: tuple[Decimal, int] | None = None
    later: tuple[Decimal, int] | None = None
    for k, o in enumerate(s.offers):
        why = fits(o, method, bank)
        v, reason = saving(o, price) if not why else (None, why)
        if v is None:
            t.skipped.append(f"{o.label}: {reason}")
        elif o.timing == "unclear":
            t.skipped.append(f"{o.label}: the page doesn't say clearly if this comes off today or later. Please check")
        elif o.timing == "later":
            later = max(later or (D0, k), (v, k))
        elif not o.bank and o.pay == "any":      # a coupon or discount for everyone
            t.lines.append(Line(label=o.label, value=-v, status=o.amount.status if o.amount else "check", ref=f"{i}.offers.{k}"))
        else:                                   # payment offers don't add up: only the best one counts
            if best:
                lose = min(best, (v, k))
                t.skipped.append(f"{s.offers[lose[1]].label}: only one payment offer can be used, and another saves more")
            best = max(best or (D0, k), (v, k))
    for found, into, sign in ((best, t.lines, -1), (later, t.later, 1)):
        if found:
            o = s.offers[found[1]]
            into.append(Line(label=o.label, value=sign * found[0], status=o.amount.status if o.amount else "check", ref=f"{i}.offers.{found[1]}"))
    t.total = max(D0, sum((x.value for x in t.lines), D0))
    t.sure = all(x.status != "check" for x in t.lines) and not t.notes
    return t


def table(shots: list[Shot], match: Match, accepted: bool = False) -> list[Row]:
    money, rows = {s.currency for s in shots}, []
    blocked = "" if len(shots) > 1 else "Add a second shop to compare"
    if len(money) > 1:
        blocked = "The prices are in different currencies"
    elif match.verdict == "different" and not accepted:
        blocked = "These look like different products"
    elif match.verdict == "unsure" and not accepted:
        blocked = "Check that this is the same product first"
    for key, label, method, bank in options(shots):
        totals = [total(i, s, method, bank) for i, s in enumerate(shots)]
        row = Row(key=key, label=label, totals=totals, message=blocked)
        ranked = sorted((t for t in totals if t.total is not None), key=lambda t: t.total)
        if not blocked and len(ranked) == len(shots) > 1:
            if ranked[0].total == ranked[1].total and all(t.sure for t in totals):
                row.message = "Same price"
            elif any(x.status == "check" for t in totals for x in t.lines):
                row.message = "Check the orange number first"       # never name a winner from a number nobody proved
            else:
                row.winner, row.saving = ranked[0].shot, ranked[1].total - ranked[0].total
                if any(t.notes for t in totals):
                    row.message = "Without the costs that aren't shown"
        elif not blocked and len(shots) > 1:
            row.message = "One price couldn't be read"
        rows.append(row)
    return rows
