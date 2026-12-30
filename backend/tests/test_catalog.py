"""Our own product search: by words, by meaning, and where the free AI plan may be used."""
import re

import pytest

from app import catalog, config, main


def names(q, **k):
    return [h.name for h in catalog.search(q, **k).items]


def kinds(q, **k):
    return [h.kind for h in catalog.search(q, **k).items]


def test_the_list_is_clean():
    assert len(catalog.BASE) > 350 and len({p.name.lower() for p in catalog.BASE}) == len(catalog.BASE)
    assert not any(re.search(r"₹|rs\.? ?\d", p.text, re.I) for p in catalog.BASE)          # names only, never prices


def test_everyday_words_and_typing_mistakes():
    assert "protein" in kinds("gym powder")[0] and "protein" in kinds("protien powdr")[0]
    assert kinds("laptop")[0] == "laptop" and kinds("chai")[0] == "tea"
    assert set(names("airdopes")) == {"boAt Airdopes 141", "boAt Airdopes 131"}


@pytest.mark.parametrize("q", ["boAt Airdopes 141", "tata tea gold 1 kg", "iphone 17 256gb", "samsung galaxy s26", "iphone 21", "qwertyzz", ""])
def test_a_full_name_or_an_unknown_one_goes_to_the_shops(q):
    assert catalog.search(q).direct


def test_size_is_kept_and_budget_is_ignored():
    r = catalog.search("whey protein 1 kg under ₹3,000")
    assert r.size == "1 kg" and not r.direct
    assert catalog.core("wireless earphones under 2000") == ["wireless", "earphone"]


def test_abroad_only_shows_what_is_sold_there():
    assert "Tata Tea Gold" in names("tata tea") and "Tata Tea Gold" not in names("tata tea", country="us")
    assert names("macbook", country="us") == ["Apple MacBook Air M4"]


def test_suggestions_while_typing():
    assert names("aird", typing=True)[0].startswith("boAt Airdopes") and len(names("a b c d e f", typing=True)) <= 8


@pytest.mark.parametrize("country, ok", [("IN", True), ("US", True), ("GB", False), ("DE", False), ("CH", False), ("NO", False), ("XX", False), ("T1", False), ("", False), (None, False)])
def test_where_the_free_ai_is_allowed(country, ok):
    assert catalog.ai_for(country) is ok


@pytest.fixture
def meaning(db, ai, monkeypatch):
    def answer(path, body):                                 # things for cutting hair point one way, everything else another
        def vec(t):
            v = [0.01] * 768
            v[0 if re.search("trimmer|barber", t.lower()) else 1] = 1.0
            return v
        return 200, {"embeddings": [{"values": vec(r["content"]["parts"][0]["text"])} for r in body["requests"]]}
    ai.answer = answer
    monkeypatch.setattr(catalog, "_ready", False)
    catalog._cache.clear()
    catalog._used["n"] = 0
    with catalog._db() as c:
        c.execute("DELETE FROM product_vectors")
        c.execute("DELETE FROM own_products")
    catalog._index["at"] = 0
    yield ai
    monkeypatch.undo()
    catalog._index.update(at=0, index=catalog.Index(catalog.BASE))


def test_search_by_meaning(meaning):
    assert catalog.build(wait=0) == len(catalog.BASE) and catalog.build(wait=0) == 0        # only new products are embedded
    assert catalog.search("barber gadget").direct                                           # the words alone don't know it
    r = catalog.search("barber gadget", ai=True)
    assert r.meaning and {h.kind for h in r.items} == {"trimmer"} and r.items[0].by == "meaning"
    n = len(meaning.requests)
    catalog.search("Barber  gadget", ai=True)
    assert len(meaning.requests) == n                                                       # the same search asks Gemini once


def test_ai_is_used_only_where_allowed(meaning, client):
    catalog.build(wait=0)
    n = len(meaning.requests)
    for h in ({}, {"cf-ipcountry": "GB"}):
        assert client.get("/api/products", params={"q": "barber gadget"}, headers=h).json()["meaning"] is False
        assert client.get("/api/config", headers=h).json()["ai"] is False
    assert client.get("/api/products", params={"q": "barb", "typing": True}, headers={"cf-ipcountry": "IN"}).json()["meaning"] is False
    assert len(meaning.requests) == n
    assert client.get("/api/products", params={"q": "barber gadget"}, headers={"cf-ipcountry": "IN"}).json()["meaning"] is True


def test_words_still_work_when_the_ai_fails(meaning):
    catalog.build(wait=0)
    meaning.answer = lambda path, body: (500, {"error": {"message": "x"}})
    r = catalog.search("gym powder", ai=True)
    assert r.items and not r.meaning


def test_daily_number(meaning, monkeypatch):
    catalog.build(wait=0)
    monkeypatch.setattr(config, "MEANING_LIMIT", 1)
    assert catalog.search("barber gadget", ai=True).meaning and not catalog.search("barber tool", ai=True).meaning


def test_owner_adds_and_removes(meaning, client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_TOKEN", "owner")
    monkeypatch.setattr(main.catalog, "start", lambda: None)
    t = {"x-token": "owner"}
    new = {"name": "Nakpro Gold Whey", "kind": "whey protein powder", "words": "gym powder"}
    assert client.post("/api/own", json=new).status_code == 401
    assert client.post("/api/own", json=new, headers=t).status_code == 201
    assert client.post("/api/own", json=new, headers=t).status_code == 422
    assert names("nakpro") == ["Nakpro Gold Whey"]
    pid = client.get("/api/own", headers=t).json()[0]["own"]
    assert client.delete(f"/api/own/{pid}", headers=t).status_code == 200 and names("nakpro") == []
