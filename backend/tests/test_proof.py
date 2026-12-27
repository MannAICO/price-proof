"""The second reader: right numbers are found in the right place, wrong ones are not confirmed."""
import json

import pytest
from PIL import Image, ImageDraw, ImageFont

from app import ocr, proof
from app.examples import FOLDER
from app.models import RawAmount

INDEX = json.loads((FOLDER / "examples.json").read_text())


@pytest.fixture(scope="module")
def page():
    img = Image.open(FOLDER / "phone-india-2.png").convert("RGB")
    return img, ocr.read(img), INDEX["phone-india"]["shots"][1]


def look(page, value, label, box=None, cur="INR"):
    img, words, _ = page
    return proof.check(img, words, RawAmount(value=value, box_2d=box), label, set(), cur)


def test_right_numbers_are_confirmed_where_they_are(page):
    img, words, s = page
    used = set()
    for label, a in [("price", s["price"]), *[(f["label"], f["amount"]) for f in s["fees"]], *[(o["label"], o["amount"]) for o in s["offers"]]]:
        got = proof.check(img, words, RawAmount(**{**a, "box_2d": None}), label, used)
        assert got.status == "confirmed", (label, a["value"], got.why)
        top, left, bottom, right = (v / 1000 for v in a["box_2d"])
        x, y = (got.box[0] + got.box[2]) / 2, (got.box[1] + got.box[3]) / 2
        assert left - .005 <= x <= right + .005 and top - .008 <= y <= bottom + .008, label


@pytest.mark.parametrize("wrong", [24000, 74000, 14000, 400, 40000, 4100, 8000])
def test_misread_numbers_are_not_confirmed(page, wrong):
    """24,000 is what Tesseract itself often reads for ₹4,000. Both readers making that mistake must not count as proof."""
    assert look(page, wrong, "SBI credit card").status == "check"


def test_free_delivery_and_unreadable(page):
    assert look(page, 0, "delivery").status == "confirmed"
    assert look(page, None, "price").value is None
    far = look(page, 123456, "price", [100, 100, 140, 300])
    assert far.status == "check" and far.box                     # the model's own box is still shown, marked as not proved


def test_same_amount_twice_gets_two_places():
    img = Image.open(FOLDER / "phone-india-2.png").convert("RGB")
    words, used = ocr.read(img), set()
    a = proof.check(img, words, RawAmount(value=299), "Protect Promise Fee", used)
    b = proof.check(img, words, RawAmount(value=299), "Protect Promise Fee", used)
    assert a.status == "confirmed" and b.status == "check"


def test_dollars_and_cents():
    img = Image.open(FOLDER / "laptop-usa-2.png").convert("RGB")
    page = img, ocr.read(img), None
    assert look(page, 4.5, "Handling charge", cur="USD").status == "confirmed"
    assert look(page, 45, "Handling charge", cur="USD").status == "check"
    assert look(page, 450, "Handling charge", cur="USD").status == "check"


def test_same_amount_in_the_next_card_is_not_used_as_proof():
    """From a real shop page: two cards side by side, both 4,000 off, and the first pass read only the one on the right."""
    img = Image.new("RGB", (1600, 700), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(26)
    for x, bank in ((200, "ICICI"), (700, "Axis")):
        d.text((x, 300), "Rs 4,000 off", fill="black", font=font)
        d.text((x, 340), bank, fill="black", font=font)
    words = [w for w in ocr.read(img) if w.x0 > 600]
    hint = [428, 125, 472, 219]                                   # top, left, bottom, right, out of 1000
    got = proof.check(img, words, RawAmount(value=4000, box_2d=hint), "ICICI", set())
    assert got.status == "confirmed" and got.box[0] * 1600 < 400
    ImageDraw.Draw(img).rectangle((180, 280, 420, 334), fill="white")          # now nothing is written there
    got = proof.check(img, words, RawAmount(value=4000, box_2d=hint), "ICICI", set())
    assert got.status == "check"
