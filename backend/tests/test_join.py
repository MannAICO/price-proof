"""One product is shown once, single packs come first, and no shop gets lost."""
import httpx
import pytest

from app import config, find

T = "Heritage Nourish High Protein Paneer 240 g"
ROWS = [("Heritage Nourish High Protein Paneer Combo", "Zepto", 384), ("Heritage Nourish High Protein Paneer Combo", "Zepto", 256), (T, "Zepto", 128),
        (T, "JioMart Grocery", 95), (T, "JioMart Grocery", 99), (T, "JioMart Grocery", 150)]


def rows(*r):
    return {"shopping_results": [{"title": t, "source": s, "extracted_price": p, "immersive_product_page_token": f"tok{k}"} for k, (t, s, p) in enumerate(r)]}


def test_the_same_product_once_and_combos_last():
    got = find.items(rows(*ROWS), "Heritage Nourish High Protein Paneer 240 g")
    assert [(i.title, i.price, i.fits) for i in got] == [(T, 95, True), (ROWS[0][0], 384, False), (ROWS[0][0], 256, False)]
    assert (got[0].shop, got[0].shops, got[0].top, got[0].token) == ("JioMart Grocery", 2, 150, "tok3") and got[1].why == "A combo of several packs"


def test_single_packs_come_first_even_when_the_photo_shows_no_size():
    got = find.items(rows(*ROWS), "Heritage NOURISH+ HIGH PROTEIN PANEER")
    assert [i.price for i in got] == [95, 384, 256] and all(i.fits for i in got)
    assert find.items(rows(*ROWS), "Heritage Nourish High Protein Paneer Combo")[0].price == 384


def test_a_combo_is_fine_when_asked_or_when_no_size_was_said():
    assert all(i.fits for i in find.items(rows(("Logitech Wireless Keyboard Mouse Combo", "A", 1500)), "logitech wireless keyboard mouse"))
    assert all(i.fits for i in find.items(rows(*ROWS[:1]), "heritage nourish high protein paneer combo"))


def test_short_names_and_other_sizes_stay_apart():
    assert len(find.items(rows(("Paneer 200 g", "A", 90), ("Paneer 200 g", "B", 80)), "paneer 200 g")) == 2
    assert len(find.items(rows(("Acme Whey Protein Gold 1 kg", "A", 900), ("Acme Whey Protein Gold 2 kg", "B", 1700)), "acme whey protein gold")) == 2


def test_one_odd_price_is_not_the_lowest():
    assert find.items(rows((T, "A", 5), (T, "B", 128), (T, "C", 130)), T)[0].price == 128


@pytest.fixture
def world(monkeypatch):
    page = {"stores": [{"name": "JioMart Grocery", "title": T, "extracted_price": 95, "link": "https://www.jiomart.com/p/1", "shipping_extracted": 0}]}
    calls = []

    def get(url, params, timeout):
        calls.append(params["engine"])
        d = rows(*ROWS) if params["engine"] == "google_shopping" else {"product_results": {"title": T, **page}}
        return httpx.Response(200, json=d, request=httpx.Request("GET", url))
    monkeypatch.setattr(config, "SERPAPI_KEY", "k")
    monkeypatch.setattr(find.httpx, "get", get)
    find._cache.clear()
    find._used.update(n=0, public=0)
    return page, calls


def test_the_other_shop_is_in_the_comparison_for_free(world):
    page, calls = world
    first = find.search(T, "in").items[0]
    r = find.stores(first.token, first.title, "INR", query=T)
    assert [(s.shop, s.total, s.counts) for s in r.stores] == [("JioMart Grocery", 95, True), ("Zepto", 128, True)] and len(calls) == 2
    assert r.stores[1].token == "tok2" and r.stores[0].token == ""


def test_shops_that_hide_the_size_are_not_pushed_out(world):
    page, _ = world
    page["stores"][0].update(title="Heritage Nourish High Protein Paneer", link="https://www.jiomart.com/p/1")
    first = find.search(T, "in").items[0]
    assert all(s.counts for s in find.stores(first.token, first.title, "INR", query=T).stores)


def test_without_the_search_only_the_page_is_used(world):
    assert len(find.stores("tok3", T, "INR", query="something else").stores) == 1
