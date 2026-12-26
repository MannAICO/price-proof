"""How good is the proof check? No AI key needed.

1. Give it the RIGHT number: does it confirm it, and is the box in the right place?
2. Give it a WRONG number, the way an AI model could misread it: does it refuse to confirm it?
The model's own box is NOT given, so this is the hard version of the job.
"""
import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app import match, ocr, proof                                       # noqa: E402
from app.models import Amount, RawAmount, RawReading, Shot               # noqa: E402


def amounts(r):
    yield "price", r["price"], r["product"]["title"]
    if r["delivery"]:
        yield "delivery", r["delivery"], "delivery shipping"
    for i, f in enumerate(r["fees"]):
        yield f"fees.{i}", f["amount"], f["label"]
    for i, o in enumerate(r["offers"]):
        if o["amount"]:
            yield f"offers.{i}", o["amount"], f'{o["bank"] or ""} {o["label"]}'


def spoil(v, r):
    """Common misreadings: one digit wrong, two digits swapped, a digit lost or added in front."""
    whole = str(int(v))
    kinds = ["digit", "front+", *(["front-", "swap"] if len(whole) > 2 else [])]
    k = r.choice(kinds)
    if k == "digit":
        i = r.randrange(len(whole))
        new = whole[:i] + r.choice([d for d in "123456789" if d != whole[i]]) + whole[i + 1:]
    elif k == "swap":
        i = r.randrange(len(whole) - 1)
        new = whole[:i] + whole[i + 1] + whole[i] + whole[i + 2:]
    else:
        new = whole[1:].lstrip("0") if k == "front-" else r.choice("1234578") + whole
    new = new or "1"
    return float(new) + (v - int(v)) if new != whole else float(int(v) + 1)


def one(job):
    folder, s, seed = job
    r = random.Random(seed)
    n = ok = placed = wrong = caught = 0
    missed, fooled = [], []
    img = Image.open(folder / s["file"]).convert("RGB")
    words, cur = ocr.read(img), s["reading"]["currency"]
    real, used = {round(a["value"], 2) for _, a, _ in amounts(s["reading"]) if a["value"] is not None}, set()
    for key, a, label in amounts(s["reading"]):
        got = proof.check(img, words, RawAmount(value=a["value"], text=a["text"]), label, used, cur)
        n += 1
        if got.status == "confirmed":
            ok += 1
            b, t = got.box, s["boxes"][key]
            cx, cy = (b[0] + b[2]) / 2 * img.width, (b[1] + b[3]) / 2 * img.height
            if t[0] - 4 <= cx <= t[2] + 4 and t[1] - 4 <= cy <= t[3] + 4:
                placed += 1
            else:
                missed.append(f'{s["file"]} {key} {a["value"]}: box in the wrong place')
        else:
            missed.append(f'{s["file"]} {key} {a["value"]}: not confirmed')
        if a["value"]:
            bad = spoil(a["value"], r)
            if round(bad, 2) in real:
                continue                                             # that number really is somewhere else on the page
            got = proof.check(img, words, RawAmount(value=bad, text=""), label, set(), cur)
            wrong += 1
            caught += got.status == "check"
            if got.status != "check":
                fooled.append(f'{s["file"]} {key}: {a["value"]} given as {bad}, still confirmed')
    return (n, ok, placed, wrong, caught), missed, fooled


def main():
    folder = Path(args[0]) if (args := [a for a in sys.argv[1:] if not a.startswith("--")]) else HERE / "shots"
    truth = json.loads((folder / "truth.json").read_text())
    n = ok = placed = wrong = caught = 0
    missed, fooled = [], []
    with Pool(2) as pool:
        for part in pool.imap(one, [(folder, s, 100 + i) for i, s in enumerate(truth["shots"])]):
            n, ok, placed, wrong, caught = (a + b for a, b in zip((n, ok, placed, wrong, caught), part[0]))
            missed += part[1]
            fooled += part[2]
    by_file = {s["file"]: s["reading"] for s in truth["shots"]}
    right = 0
    for p in truth.get("pairs", []):
        raws = RawReading.model_validate({"shots": [by_file[f] for f in p["files"]]}).shots
        m = match.compare([Shot(shop=x.shop, currency=x.currency, product=x.product, price=Amount()) for x in raws])
        right += (m.verdict in ("same", "colour")) == p["same"]
    out = {"screenshots": len(truth["shots"]), "numbers": n, "confirmed": ok, "right_place": placed, "wrong_numbers": wrong, "wrong_caught": caught,
           "pairs": len(truth.get("pairs", [])), "pairs_right": right}
    print(*missed, *fooled, sep="\n")
    print(json.dumps(out, indent=1))
    print(f"Right numbers confirmed in the right place: {placed / n:.1%}   Wrong numbers caught: {caught / max(1, wrong):.1%}")
    return out


if __name__ == "__main__":
    out = main()
    if "--save" in sys.argv:
        p = HERE.parent / "backend/app/score.json"
        old = json.loads(p.read_text()) if p.exists() else {}
        p.write_text(json.dumps({**old, "proof": out}, indent=1))
