"""Draws screenshots of invented shops, with the right answer for every number and its exact place.

python eval/make_shots.py [folder] [seed]  -> eval/<folder>/*.png + truth.json (50 screenshots, 25 pairs)
python eval/make_shots.py examples         -> the ready examples on the website
"""
import asyncio
import json
import random
import sys
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).parent
SIGN = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
FONTS = ["Inter, 'Liberation Sans', sans-serif", "'DejaVu Sans', sans-serif", "Roboto, 'Liberation Sans', sans-serif", "'Noto Sans', 'DejaVu Sans', sans-serif", "Lato, 'DejaVu Sans', sans-serif"]
SHOPS = [("Shopella", "#0b6e4f"), ("Kartwise", "#7a1fa2"), ("Bytehaus", "#1f2937"), ("Dealnook", "#b3261e"), ("Northmart", "#0a4d8c")]


def money(v, cur):
    s = f"{v:.2f}" if v != int(v) else str(int(v))
    whole, _, cents = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        step, parts = (2 if cur == "INR" else 3), []
        while head:
            parts.insert(0, head[-step:])
            head = head[:-step]
        whole = ",".join(parts + [tail])
    return SIGN[cur] + whole + ("." + cents if cents else "")


def page(s, style, font, colour):
    cur, p = s["currency"], s["product"]
    n = lambda v, k, pre="", cls="": f'<span class="{cls}">{pre}<span data-k="{k}">{money(v, cur)}</span></span>'
    specs = " ".join(filter(None, [p.get("storage"), p.get("ram"), p.get("size")]))
    title = f'{p["brand"]} {p["model"]}' + (f' ({specs}, {p["colour"]})' if specs else f' - {p["colour"]}')
    price = n(s["price"], "price", cls="price")
    mrp = f'<s>{money(s["mrp"], cur)}</s> <span class="pc">{round(100 - 100 * s["price"] / s["mrp"])}% off</span>' if s.get("mrp") else ""
    fees = "".join(f'<div class="fee">+{n(f["v"], f"fees.{i}")} {f["label"]} ›</div>' for i, f in enumerate(s["fees"]))
    d = s["delivery"]
    delivery = "" if d is None else f'<div class="del">{"<b data-k=delivery>FREE</b> delivery" if d == 0 else "Delivery " + n(d, "delivery")} by Mon, 28 Dec</div>'
    offers = ""
    for i, o in enumerate(s["offers"]):
        if o.get("percent"):
            big = f'{o["percent"]}% {"back" if o["timing"] == "later" else "off"}'
        else:
            big = f'{"Up to " if o.get("up_to") else ""}{n(o["v"], f"offers.{i}")} {"cashback" if o["timing"] == "later" else "off"}'
        small = f'Min. spend {money(o["min"], cur)}' if o.get("min") else ("Added to your wallet in 90 days" if o["timing"] == "later" else "Apply")
        offers += f'<div class="of"><div class="big">{big}</div><div>{o["label"]}</div><div class="sm">{small}</div></div>'
    css = {
        0: ".offers{display:grid;grid-template-columns:1fr 1fr;gap:12px}.of{border:1px solid #ccd;border-radius:10px;padding:12px}",
        1: ".offers{background:#dff0fb;border-radius:14px;padding:14px}.of{background:#fff;border-radius:8px;padding:10px;margin-bottom:8px}.of .big{color:#17633f}",
        2: f".offers{{background:{colour};color:#fff;border-radius:6px;padding:16px}}.of{{border-bottom:1px solid #ffffff55;padding:9px 0}}.offers h3{{color:#fff}}.of .sm{{color:#ffffffcc}}",
    }[style]
    return f'''<meta charset="utf-8"><style>*{{box-sizing:border-box;margin:0}}body{{font-family:{font};width:1180px;background:#fff;color:#1c1c1c;font-size:16px}}
header{{background:{colour};color:#fff;padding:14px 26px;font-size:24px;font-weight:700;display:flex;gap:40px;align-items:center}}header i{{flex:1;background:#fff;height:34px;border-radius:6px;font:15px sans-serif;color:#777;padding:8px 12px}}
main{{display:flex;gap:34px;padding:26px}}.pic{{width:440px;height:470px;background:linear-gradient(160deg,#eef1f4,#d5dbe2);border-radius:12px;display:grid;place-items:center}}
.dev{{width:150px;height:300px;border-radius:26px;background:{s.get("paint", "#333")};box-shadow:0 14px 30px #0003}}.info{{flex:1}}h1{{font-size:23px;font-weight:600;margin-bottom:8px}}.rate{{color:#666;font-size:14px;margin-bottom:14px}}
.price{{font-size:{[34, 30, 38][style]}px;font-weight:700}}s{{color:#888;margin-left:8px}}.pc{{color:#17803d}}.fee{{font-size:13px;color:#6b6b6b;margin:6px 0}}.del{{margin:12px 0 16px}}h3{{font-size:16px;margin-bottom:10px}}.big{{font-size:19px;font-weight:700}}.sm{{font-size:13px;color:#666}}{css}
.buy{{margin-top:18px;background:#f5c518;border-radius:8px;padding:13px;text-align:center;font-weight:600}}</style>
<header>{s["shop"]}<i>{p["brand"].lower()} {p["model"].lower()}</i><span style="font-size:15px">Cart</span></header><main><div class="pic"><div class="dev"></div></div><div class="info"><h1>{title}</h1><div class="rate">4.{s.get("star", 4)} ★ {s.get("votes", 812)} ratings</div>
<div>{price} {mrp}</div>{fees}{delivery}<div class="offers"><h3>Available offers</h3>{offers or "<div>No offers right now</div>"}</div><div class="buy">Buy now</div></div></main>'''


def as_reading(s, boxes, w, h):
    def amount(v, key, text):
        b = boxes.get(key)
        return {"value": v, "text": text, "box_2d": [round(b[1] / h * 1000), round(b[0] / w * 1000), round(b[3] / h * 1000), round(b[2] / w * 1000)] if b else None}
    cur = s["currency"]
    return {"shop": s["shop"], "currency": cur, "product": {**s["product"], "title": f'{s["product"]["brand"]} {s["product"]["model"]}'},
            "price": amount(s["price"], "price", money(s["price"], cur)),
            "delivery": None if s["delivery"] is None else amount(s["delivery"], "delivery", "FREE delivery" if s["delivery"] == 0 else f'Delivery {money(s["delivery"], cur)}'),
            "fees": [{"label": f["label"], "amount": amount(f["v"], f"fees.{i}", f'+{money(f["v"], cur)} {f["label"]}'), "pay": f.get("pay", "any")} for i, f in enumerate(s["fees"])],
            "offers": [{"label": o["label"], "kind": o.get("kind", "discount"), "amount": None if o.get("percent") else amount(o["v"], f"offers.{i}", f'{money(o["v"], cur)} {"cashback" if o["timing"] == "later" else "off"} {o["label"]}'),
                        "percent": o.get("percent"), "cap": None, "min_spend": o.get("min"), "pay": o["pay"], "bank": o.get("bank"), "timing": o["timing"], "up_to": bool(o.get("up_to")),
                        "text": o["label"]} for i, o in enumerate(s["offers"])]}


async def draw(jobs, folder):
    out = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        pg = await b.new_page(viewport={"width": 1180, "height": 700})
        for name, s, style, font, colour in jobs:
            await pg.set_content(page(s, style, font, colour))
            await pg.evaluate("document.fonts.ready")
            boxes = await pg.evaluate("Object.fromEntries([...document.querySelectorAll('[data-k]')].map(e=>{const r=e.getBoundingClientRect();return [e.dataset.k,[r.left,r.top,r.right,r.bottom]]}))")
            h = await pg.evaluate("Math.ceil(document.body.getBoundingClientRect().height)")
            h = max(620, h)
            await pg.set_viewport_size({"width": 1180, "height": h})
            await pg.screenshot(path=str(folder / name))
            out.append({"file": name, "width": 1180, "height": h, "boxes": boxes, "reading": as_reading(s, boxes, 1180, h)})
        await b.close()
    return out


PHONES = [("Auralis", "Nova 7 Pro", 64999), ("Auralis", "Nova 7", 42990), ("Kestrel", "K12", 18499), ("Kestrel", "K12 Ultra", 91900), ("Lumio", "Book 14", 73490), ("Lumio", "Pad Mini", 27999), ("Orbit", "Buds X", 3499), ("Orbit", "Watch 5", 11250)]
BANKS = {"INR": ["SBI", "ICICI", "Axis", "HDFC", "Kotak"], "USD": ["Chase", "Citi", "Discover"], "EUR": ["N26", "Revolut"], "GBP": ["Barclays", "Monzo"]}
FEES = ["Protect Promise Fee", "Platform fee", "Handling charge", "Secure packaging fee"]


def random_pairs(count, seed=7):
    r, jobs, pairs = random.Random(seed), [], []
    for k in range(count):
        cur = r.choices(["INR", "USD", "EUR", "GBP"], [14, 5, 3, 3])[0]
        brand, model, base = r.choice(PHONES)
        base = base if cur == "INR" else round(base / 85) + r.choice([0, .99])
        storage, colour = r.choice(["128 GB", "256 GB"]), r.choice(["Black", "Silver", "Blue"])
        shops, pair = r.sample(SHOPS, 2), []
        wrong = k % 5 == 4                                   # every fifth pair shows two different products
        for j, (shop, paint) in enumerate(shops):
            price = base + (r.choice([-1, 1]) * r.randint(1, 9) * (150 if cur == "INR" else 3) if j else 0)
            unit = 1 if cur != "INR" else 100
            offers, chosen = [], r.sample(BANKS[cur], min(len(BANKS[cur]), r.randint(1, 3)))
            for bank in chosen:
                later = r.random() < .25
                offers.append({"v": r.randint(5, 45) * unit, "label": f"{bank} credit card", "bank": bank, "pay": "credit_card", "timing": "later" if later else "now", **({"min": round(base * r.choice([.5, 1.2]))} if r.random() < .25 else {})})
            if cur == "INR" and r.random() < .4:
                offers.append({"v": r.randint(1, 9) * 50, "label": "Pay with UPI", "pay": "upi", "timing": "now"})
            if r.random() < .3:
                offers.append({"v": r.randint(40, 300) * unit, "label": "Exchange your old device", "kind": "exchange", "pay": "any", "timing": "now", "up_to": True})
            product = {"brand": brand, "model": model + (" Max" if wrong and j and k % 2 == 0 else ""), "storage": ("512 GB" if wrong and j and k % 2 else storage), "colour": colour}
            s = {"shop": shop, "currency": cur, "product": product, "price": price, "mrp": round(price * r.uniform(1.05, 1.5)) if r.random() < .7 else None,
                 "fees": [{"v": r.choice([99, 299, 149, 49, 79]) if cur == "INR" else r.choice([1.99, 4.5, 2.49]), "label": x} for x in r.sample(FEES, r.choice([0, 1, 1, 2]))],
                 "delivery": r.choice([0, 0, None, 99 if cur == "INR" else 5.99]), "offers": offers, "star": r.randint(1, 8), "votes": r.randint(40, 9000), "paint": {"Black": "#26282c", "Silver": "#c9ced4", "Blue": "#33507a"}[colour]}
            name = f"shot-{len(jobs) + 1:02}.png"
            jobs.append((name, s, r.randint(0, 2), r.choice(FONTS), paint))
            pair.append(name)
        pairs.append({"files": pair, "same": not wrong})
    return jobs, pairs


def example_jobs():
    phone = {"brand": "Auralis", "model": "Nova 7 Pro", "storage": "256 GB", "colour": "Black"}
    book = {"brand": "Lumio", "model": "Book 14", "storage": "512 GB", "ram": "16 GB", "colour": "Silver"}
    A, B = SHOPS[0], SHOPS[1]
    sh = lambda shop, cur, p, price, mrp, fees, d, offers, paint="#26282c": {"shop": shop, "currency": cur, "product": p, "price": price, "mrp": mrp, "fees": fees, "delivery": d, "offers": offers, "paint": paint}
    card = lambda bank, v, **k: {"v": v, "label": f"{bank} credit card", "bank": bank, "pay": "credit_card", "timing": "now", **k}
    return {
        "phone-india": ("Same phone, two shops (India)", [
            (sh(A[0], "INR", phone, 60990, 64900, [], 0, [card("SBI", 1500), {"v": 200, "label": "Pay with UPI", "pay": "upi", "timing": "now"}, card("Axis", 2500, timing="later")]), 1, A[1]),
            (sh(B[0], "INR", phone, 62900, 69900, [{"v": 299, "label": "Protect Promise Fee"}], 0, [card("SBI", 4000), card("ICICI", 2000), card("Kartwise Axis", 5000), {"v": 30000, "label": "Exchange your old phone", "kind": "exchange", "pay": "any", "timing": "now", "up_to": True}]), 0, B[1])]),
        "laptop-usa": ("Same laptop, two shops (USA)", [
            (sh(SHOPS[2][0], "USD", book, 949, 1099, [], 14.99, [card("Chase", 40), {"v": 60, "label": "Citi credit card", "bank": "Citi", "pay": "credit_card", "timing": "later"}], "#c9ced4"), 0, SHOPS[2][1]),
            (sh(SHOPS[4][0], "USD", book, 939, None, [{"v": 4.5, "label": "Handling charge"}], 0, [card("Citi", 50), card("Discover", 25)], "#c9ced4"), 1, SHOPS[4][1])]),
        "not-the-same": ("Two phones that only look the same", [
            (sh(A[0], "INR", phone, 60990, 64900, [], 0, [card("SBI", 1500)]), 1, A[1]),
            (sh(SHOPS[3][0], "INR", {**phone, "model": "Nova 7 Pro Max"}, 58490, 61990, [], 0, [card("ICICI", 1000)]), 2, SHOPS[3][1])]),
    }


async def main():
    if "examples" in sys.argv:
        folder = HERE.parent / "backend/app/example_data"
        folder.mkdir(exist_ok=True)
        index = {}
        for key, (title, shots) in example_jobs().items():
            out = await draw([(f"{key}-{i + 1}.png", s, st, FONTS[0], c) for i, (s, st, c) in enumerate(shots)], folder)
            index[key] = {"title": title, "images": [o["file"] for o in out], "shots": [o["reading"] for o in out]}
        (folder / "examples.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
    else:
        folder = HERE / (sys.argv[1] if len(sys.argv) > 1 else "shots")
        folder.mkdir(exist_ok=True)
        jobs, pairs = random_pairs(25, int(sys.argv[2]) if len(sys.argv) > 2 else 7)
        (folder / "truth.json").write_text(json.dumps({"shots": await draw(jobs, folder), "pairs": pairs}, ensure_ascii=False, indent=1))

asyncio.run(main())
