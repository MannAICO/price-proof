"""How well does the AI model read? Needs GEMINI_API_KEY. Compares one model call with the CrewAI team.

python eval/score_reader.py eval/final --pairs 10          one AI reader
python eval/score_reader.py eval/final --pairs 10 --team   the team (three calls for each pair)
python eval/score_reader.py eval/private                   your own real screenshots (kept out of GitHub)

A number counts as right only if the value AND its meaning (price, fee, offer, now or later) are right.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "backend"))
from app import config, pipeline                                          # noqa: E402


def facts(s):
    """The things that change the final price, as simple comparable facts."""
    val = lambda a: None if not a or (a["value"] if isinstance(a, dict) else a.value) is None else round(float(a["value"] if isinstance(a, dict) else a.value), 2)
    g = (lambda o, k: o[k]) if isinstance(s, dict) else getattr
    out = {("price", val(g(s, "price")))}
    if g(s, "delivery"):
        out.add(("delivery", val(g(s, "delivery"))))
    out |= {("fee", val(g(f, "amount"))) for f in g(s, "fees")}
    out |= {("offer", (g(o, "bank") or "").lower(), g(o, "pay"), g(o, "timing"), g(o, "kind") == "exchange", val(g(o, "amount")) or float(g(o, "percent") or 0)) for o in g(s, "offers")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--pairs", type=int, default=25)
    ap.add_argument("--team", action="store_true")
    a = ap.parse_args()
    truth = json.loads((a.folder / "truth.json").read_text())
    by = {s["file"]: s["reading"] for s in truth["shots"]}
    config.DAILY_LIMIT = 10_000
    want = right = extra = same = flagged = 0
    for p in truth["pairs"][:a.pairs]:
        r = pipeline.run([(a.folder / f).read_bytes() for f in p["files"]], a.team)
        same += (r.match.verdict in ("same", "colour")) == p["same"]
        for f, shot in zip(p["files"], r.shots):
            t, got = facts(by[f]), facts(shot)
            want, right, extra = want + len(t), right + len(t & got), extra + len(got - t)
            for x in t - got:
                print(f, "missed", x)
            for x in got - t:
                print(f, "made up or wrong", x)
        flagged += len(pipeline.doubts(r.shots))
    print(json.dumps({"reader": "team" if a.team else "one", "model": config.GEMINI_MODEL, "pairs": min(a.pairs, len(truth["pairs"])), "facts": want,
                      "right": right, "wrong_or_extra": extra, "marked_please_check": flagged, "same_product_right": same}, indent=1))


if __name__ == "__main__":
    main()
