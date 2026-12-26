"""The whole path: upload, read, prove, compare, correct, learn. Gemini is a pretend server here."""
import io
import json

import pytest
from PIL import Image

from app import config, gemini, memory
from app.examples import FOLDER

INDEX = json.loads((FOLDER / "examples.json").read_text())
SHOTS = INDEX["phone-india"]["shots"]


def files(name="phone-india"):
    return [("files", (f, (FOLDER / f).read_bytes(), "image/png")) for f in INDEX[name]["images"]]


def test_examples_work_without_a_key(client):
    c = client.get("/api/config").json()
    assert c["uploads"] is False and len(c["examples"]) == 3
    r = client.get("/api/examples/phone-india").json()
    rows = {x["key"]: x for x in r["rows"]}
    assert rows["upi"]["winner"] == 0 and rows["credit_card:kartwiseaxis"]["winner"] == 1
    assert all(x["status"] == "confirmed" for x in rows["upi"]["totals"][1]["lines"])
    r = client.get("/api/examples/not-the-same").json()
    assert r["match"]["verdict"] == "different" and all(x["winner"] is None for x in r["rows"])
    assert client.get("/api/examples/nope").status_code == 404
    assert client.post("/api/read", files=files()).status_code == 503


def test_upload_is_read_proved_and_compared(client, ai):
    ai.replies["Reader"] = {"shots": SHOTS}
    r = client.post("/api/read", files=files())
    assert r.status_code == 200, r.text
    assert {x["key"]: x["winner"] for x in r.json()["rows"]}["upi"] == 0
    path, body, key = ai.requests[-1]
    assert path.endswith(":generateContent") and key == "test-key"
    assert len([p for p in body["contents"][0]["parts"] if "inline_data" in p]) == 2
    form = body["generationConfig"]["responseFormat"]["text"]
    assert form["mimeType"] == "APPLICATION_JSON" and "$ref" not in json.dumps(form["schema"])


def test_a_misread_price_is_marked_not_trusted(client, ai):
    wrong = json.loads(json.dumps(SHOTS))
    wrong[1]["price"]["value"] = 26900                       # the page says 62,900
    ai.replies["Reader"] = {"shots": wrong}
    r = client.post("/api/read", files=files()).json()
    assert r["shots"][1]["price"]["status"] == "check"
    row = {x["key"]: x for x in r["rows"]}["upi"]
    assert row["winner"] is None and "Check" in row["message"]


def test_a_correction_changes_the_answer(client):
    r = client.get("/api/examples/phone-india").json()
    r["shots"][0]["price"].update(value=70000, status="you")
    out = client.post("/api/price", json={"shots": r["shots"]}).json()
    assert {x["key"]: x["winner"] for x in out["rows"]}["upi"] == 1


def test_bad_files_codes_and_limits(client, ai, monkeypatch):
    ai.replies["Reader"] = {"shots": SHOTS}
    assert client.post("/api/read", files=[("files", ("a.png", b"not a picture", "image/png"))]).status_code == 422
    b = io.BytesIO()
    Image.new("RGB", (40, 40)).save(b, "PNG")
    assert client.post("/api/read", files=[("files", ("a.png", b.getvalue(), "image/png"))]).status_code == 422
    assert client.post("/api/read", files=files() * 2).status_code == 422
    monkeypatch.setattr(config, "UPLOAD_CODE", "open-sesame")
    assert client.post("/api/read", files=files()).status_code == 403
    assert client.post("/api/read", files=files(), data={"code": "open-sesame"}).status_code == 200
    monkeypatch.setattr(config, "DAILY_LIMIT", gemini._used["n"])
    r = client.post("/api/read", files=files(), data={"code": "open-sesame"})
    assert r.status_code == 429 and "limit" in r.json()["detail"]


def test_gemini_errors_are_plain_and_leak_nothing(client, ai):
    ai.error = 500
    r = client.post("/api/read", files=files())
    assert r.status_code == 502 and "secret" not in r.text and "test-key" not in r.text
    ai.error, ai.replies["Reader"] = None, {"shots": SHOTS[:1]}
    assert client.post("/api/read", files=files()).status_code == 502


def test_crewai_team_of_three(client, ai):
    first = json.loads(json.dumps(SHOTS))
    first[1]["price"]["value"] = 26900                       # the Reader makes a mistake
    first[1]["product"]["storage"] = None                    # and misses a detail
    ai.replies = {"Reader": {"shots": first}, "Matcher": {"products": [s["product"] for s in SHOTS]}, "Checker": {"shots": SHOTS}}
    r = client.post("/api/read", files=files(), data={"team": "true"})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["reader"] == "CrewAI team" and r["shots"][1]["price"] == {**r["shots"][1]["price"], "value": "62900.00", "status": "confirmed"}
    calls = [json.dumps(b) for p, b, _ in ai.requests]
    assert len(calls) == 3                                   # one model call for each agent, nothing hidden
    assert "26900" in calls[2] and "price = 26900" in calls[2]      # the Checker was told exactly what to look at again
    ai.error = 429
    assert client.post("/api/read", files=files(), data={"team": "true"}).status_code == 429


def test_the_app_learns_from_an_approved_correction(client, ai, db, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_TOKEN", "owner")
    ai.replies["Reader"] = {"shots": SHOTS}
    assert client.post("/api/corrections", json={"text": "Money back to your wallet", "timing": "later"}).status_code == 201
    assert client.post("/api/read", files=files()).json()["learned"] == 0        # not approved yet: not used
    assert client.get("/api/review", headers={"x-token": "guess"}).status_code == 401
    waiting = client.get("/api/review", headers={"x-token": "owner"}).json()
    assert waiting[0]["answer"] == {"timing": "later"}
    client.post(f"/api/review/{waiting[0]['id']}", json={"approve": True}, headers={"x-token": "owner"})
    r = client.post("/api/read", files=files()).json()
    assert r["learned"] == 1                                 # "cashback / wallet in 90 days" on the page has a similar meaning
    assert "Money back to your wallet" in json.dumps(ai.requests[-1][1])


def test_private_or_empty_corrections_are_refused(client, db):
    for text in ("Call 98765 43210 for cashback", "mann@example.com cashback", "12345"):
        assert client.post("/api/corrections", json={"text": text, "timing": "later"}).status_code == 422
    assert client.post("/api/corrections", json={"text": "Cashback later"}).status_code == 422


def test_memory_finds_similar_words_without_a_key(db):
    memory.add("Includes cashback", {"timing": "later"})
    memory.decide(memory.waiting()[0]["id"], True)
    assert memory.similar(["Incl. cashback"])[0]["answer"] == {"timing": "later"}
    assert memory.similar(["Free delivery tomorrow"]) == []
