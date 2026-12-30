"""Settings, photos and errors. Gemini is a pretend server here."""
import io
import json

import pytest
from PIL import Image

from app import config, find


def photo(size=(400, 300), kind="PNG"):
    b = io.BytesIO()
    Image.new("RGB", size, "white").save(b, kind)
    return b.getvalue()


def send(client, data, **form):
    return client.post("/api/find", files={"photo": ("p.png", data, "image/png")}, data=form)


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


def test_a_photo_becomes_a_search(client, ai, shops):
    ai.reply = {"seen": True, "name": "MuscleBlaze Biozyme Whey", "size": "1 kg", "variant": None}
    r = send(client, photo(kind="JPEG"))
    assert r.status_code == 200 and r.json()["from_photo"] and shops == ["MuscleBlaze Biozyme Whey 1 kg"]
    path, body, key = ai.requests[-1]
    assert path.endswith(":generateContent") and key == "test-key" and sum("inline_data" in p for p in body["contents"][0]["parts"]) == 1
    form = body["generationConfig"]["responseFormat"]["text"]
    assert form["mimeType"] == "APPLICATION_JSON" and "$ref" not in json.dumps(form["schema"])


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
