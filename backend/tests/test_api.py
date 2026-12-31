"""Settings, photos and errors. Gemini is a pretend server here."""
import io
import json
from datetime import date

import pytest
from PIL import Image

from app import config, find, main


def photo(size=(400, 300), kind="PNG"):
    b = io.BytesIO()
    Image.new("RGB", size, "white").save(b, kind)
    return b.getvalue()


def send(client, data, **form):
    return client.post("/api/photo", files={"photo": ("p.png", data, "image/png")}, data=form)


@pytest.fixture
def shops(monkeypatch):
    asked = []
    monkeypatch.setattr(config, "SERPAPI_KEY", "k")
    monkeypatch.setattr(find, "_call", lambda params, owner: asked.append(params["q"]) or {"shopping_results": []})
    return asked


def test_it_starts_without_any_key(client):
    assert client.get("/health").json() == {"status": "ok", "ai": False, "database": False, "search": False}
    c = client.get("/api/config").json()
    assert not (c["ai"] or c["chat"] or c["uploads"] or c["search"]) and len(c["countries"]) == 6
    assert client.get("/api/find/example").json()["items"]


def test_a_photo_is_read_and_no_shop_is_asked(client, ai, shops):
    ai.reply = {"seen": True, "name": "MuscleBlaze Biozyme Whey", "name_boxes": [[100, 200, 200, 800]], "variant": "Chocolate", "size": "1 kg", "size_box": [700, 100, 760, 300],
                "mrp": 3499, "mrp_text": "MRP ₹3,499.00 (incl. of all taxes)", "mrp_box": [800, 100, 850, 500], "tag": 2999, "tag_text": "Our price 2999", "tag_box": [900, 0, 990, 400]}
    r = send(client, photo(kind="JPEG"))
    assert r.status_code == 200 and not shops
    d = r.json()
    assert (d["name"], d["size"], d["mrp"], d["tag"]) == ("MuscleBlaze Biozyme Whey Chocolate", "1 kg", "3499.00", "2999.00")
    assert d["marks"]["name"] == {"left": 20, "top": 10, "width": 60, "height": 10} and set(d["marks"]) == {"name", "size", "mrp", "tag"}
    path, body, key = ai.requests[-1]
    assert path.endswith(":generateContent") and key == "test-key" and sum("inline_data" in p for p in body["contents"][0]["parts"]) == 1
    form = body["generationConfig"]["responseFormat"]["text"]
    assert form["mimeType"] == "APPLICATION_JSON" and "$ref" not in json.dumps(form["schema"])


@pytest.mark.parametrize("value, words, kept", [(3499, "MRP Rs. 3,499/-", "3499.00"), (12999, "₹12,999", "12999.00"), (99.5, "MRP 99.50", "99.50"), (3499, "MRP ₹3,999", None),
                                                (3499, "", None), (-5, "-5", None), (499, "MRP ₹1,499", None), (149900, "₹1,49,900", "149900.00")])
def test_a_price_must_be_in_the_words_that_were_read(client, ai, value, words, kept):
    ai.reply = {"seen": True, "name": "Soap", "mrp": value, "mrp_text": words, "mrp_box": [1, 1, 100, 100]}
    d = send(client, photo()).json()
    assert d["mrp"] == kept and ("mrp" in d["marks"]) == (kept is not None)


@pytest.mark.parametrize("box", [None, [1, 2, 3], [500, 100, 400, 200], [0, 0, 1000, 1000], [0, 0, 2000, 100], [10, 10, 11, 500]])
def test_a_box_that_makes_no_sense_is_not_drawn(client, ai, box):
    ai.reply = {"seen": True, "name": "Soap", "name_boxes": [box] if box else []}
    r = send(client, photo())
    assert r.status_code == 200 and r.json()["marks"] == {}


def test_one_number_is_not_used_twice(client, ai):
    ai.reply = {"seen": True, "name": "Soap", "mrp": 99, "mrp_text": "MRP 99", "mrp_box": [1, 1, 50, 50], "tag": 99, "tag_text": "MRP 99", "tag_box": [1, 1, 50, 50]}
    d = send(client, photo()).json()
    assert d["mrp"] == "99.00" and d["tag"] is None


def test_bad_photos_and_the_code(client, ai, shops, monkeypatch):
    ai.reply = {"seen": True, "name": "Soap", "size": None, "variant": None}
    assert send(client, b"not a picture").status_code == 422 and send(client, photo((40, 40))).status_code == 422
    monkeypatch.setattr(config, "MAX_BYTES", 100)
    assert send(client, photo()).status_code == 422
    monkeypatch.undo()


def test_a_photo_needs_the_code(client, ai, shops, monkeypatch):
    ai.reply = {"seen": True, "name": "Soap", "size": None, "variant": None}
    monkeypatch.setattr(config, "UPLOAD_CODE", "open-sesame")
    assert send(client, photo()).status_code == 403 and send(client, photo(), code="open-sesame").status_code == 200


def test_no_code_where_the_free_plan_is_allowed(client, ai, shops, monkeypatch):
    ai.reply = {"seen": True, "name": "Soap"}
    monkeypatch.setattr(config, "UPLOAD_CODE", "open-sesame")
    monkeypatch.setattr(config, "PUBLIC_PHOTOS", 2)
    monkeypatch.setattr(main, "_photos", {"day": date.today(), "n": 0})
    at = lambda c: {"cf-ipcountry": c}
    post = lambda c: client.post("/api/photo", files={"photo": ("p.png", photo(), "image/png")}, headers=at(c))
    assert client.get("/api/config", headers=at("IN")).json()["needs_code"] is False and client.get("/api/config", headers=at("GB")).json()["needs_code"] is True
    assert [post(c).status_code for c in ("GB", "DE", "CH", "XX", "IN", "US")] == [403, 403, 403, 403, 200, 200]
    r = post("IN")
    assert r.status_code == 429 and "type the name" in r.json()["detail"]
    assert send(client, photo(), code="open-sesame").status_code == 200             # the owner is not counted


def test_gemini_errors_are_plain_and_leak_nothing(client, ai, shops):
    for error, status in ((500, 502), (429, 429)):
        ai.error = error
        r = send(client, photo())
        assert r.status_code == status and "secret" not in r.text and "test-key" not in r.text
    ai.error, ai.reply = None, {"seen": False, "name": ""}
    assert "can't tell which product" in send(client, photo()).json()["detail"]


def test_the_old_card_page_is_gone(client):
    for path in ("/api/read", "/api/price", "/api/corrections", "/api/examples/phone-india", "/api/review", "/api/score"):
        assert client.get(path).status_code in (404, 405) and client.post(path, json={}).status_code in (404, 405)


def test_a_name_on_four_lines_gets_one_box_around_all_of_them(client, ai):
    """A real paneer packet: logo, NOURISH+, HIGH PROTEIN, PANEER. The box used to cut through the words."""
    ai.reply = {"seen": True, "name": "Heritage NOURISH+ HIGH PROTEIN PANEER",
                "name_boxes": [[165, 415, 255, 615], [255, 325, 330, 700], [385, 250, 425, 515], [430, 250, 487, 515], [0, 0, 1000, 1000], [5, 5]]}
    assert send(client, photo()).json()["marks"]["name"] == {"left": 25, "top": 16.5, "width": 45, "height": 32.2}
