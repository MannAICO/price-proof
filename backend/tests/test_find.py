"""Finding the cheapest shop. SerpApi is a pretend one here, with the fields its documentation lists."""
import io
import json
from decimal import Decimal

import httpx
import pytest
from PIL import Image

from app import config, find


@pytest.mark.parametrize("title,kind,amount", [
    ("MuscleBlaze Whey 1 kg, 25 g protein per scoop", "kg", "1"), ("Whey 2kg / 4.4 lb", "kg", "2"), ("Whey 500 g Pack of 2", "kg", "1"),
    ("Biozyme Whey 2 x 500g", "kg", "1"), ("Shampoo 650ml", "litre", "0.65"), ("Fish oil 60 capsules", "piece", "60")])
def test_pack_sizes(title, kind, amount):
    got = find.size_of(title)
    assert got[0] == kind and abs(got[1] - Decimal(amount)) < Decimal("0.001")


@pytest.mark.parametrize("title", ["Samsung Galaxy S26 5G 256 GB", "Bosch 7 kg Washing Machine", "Nike shoes size 9", "Dumbbell 10 kg"])
def test_things_not_sold_by_weight(title):
    assert find.size_of(title) is None


def test_other_products_are_pushed_down():
    ok = lambda q, t: find.fit(q, t) == ""
    assert ok("muscleblaze biozyme whey 1kg", "MuscleBlaze Biozyme Performance Whey Protein (1 kg, Chocolate)")
    assert not ok("muscleblaze biozyme whey 1kg", "MuscleBlaze Biozyme Whey 2 kg")
    assert not ok("muscleblaze whey gold 1kg", "MuscleBlaze Biozyme Whey 1 kg")
    assert not ok("iphone 18 pro 256gb", "Apple iPhone 18 Pro Max 256GB")
    assert not ok("iphone 18 pro", "Spigen Case for iPhone 18 Pro")
    assert not ok("iphone 18 pro", "Apple iPhone 18 Pro (Refurbished)")
    assert ok("iphone 18 pro 256 gb black", "Apple iPhone 18 Pro (Black, 256 GB)")


def shop(name, price, title="Whey 1 kg", **k):
    return {"name": name, "title": title, "extracted_price": price, "link": f"https://{name.lower()}.example/p", **k}


def run(*s, title="Whey 1 kg"):
    return find.compare({"product_results": {"title": title, "stores": list(s)}}, title, "INR")


def test_delivery_is_part_of_the_price():
    r = run(shop("A", 2000, shipping_extracted=150), shop("B", 2100, shipping_extracted=0))
    assert r.stores[r.winner].shop == "B" and r.saving == 50


def test_big_pack_wins_on_price_for_one_kg():
    r = run(shop("A", 2499, shipping_extracted=0), shop("B", 4400, "Whey 2 kg", shipping_extracted=0))
    assert r.by_unit and r.stores[0].shop == "B" and r.stores[0].unit.price == 2200 and r.saving == 299


def test_sold_out_used_and_far_too_cheap_never_win():
    r = run(shop("Fake", 700, shipping_extracted=0), shop("Out", 1500, details_and_offers=["Out of stock"]), shop("Old", 1400, "Whey 1 kg refurbished"),
            shop("A", 2000, shipping_extracted=0), shop("B", 2100, shipping_extracted=0), shop("C", 2200, shipping_extracted=0))
    assert r.stores[r.winner].shop == "A"
    assert {s.shop for s in r.stores if not s.counts} == {"Fake", "Out", "Old"}


def test_unknown_delivery_is_said_and_free_over_an_amount_is_not_free():
    r = run(shop("A", 2000, details_and_offers=["Free delivery over ₹5,000"]), shop("B", 2100, details_and_offers=["Free delivery"]))
    assert r.stores[0].delivery is None and "Delivery cost" in r.message and r.stores[1].delivery == 0


def test_no_winner_without_a_second_shop_and_equal_prices_are_named():
    assert run(shop("A", 2000)).winner is None
    assert run(shop("A", 2000), shop("B", 2000)).winner == 0
    assert run().winner is None


def test_unsafe_links_are_dropped():
    r = run(shop("A", 2000) | {"link": "javascript:alert(1)"}, shop("B", 2100))
    assert r.stores[0].link.startswith("https://www.google.com/search?q=A+") and find._link("http://x.example") == ""
    assert find._link("https://a.example/p?q=it's 1 kg") == "https://a.example/p?q=it%27s%201%20kg"


@pytest.fixture
def serp(monkeypatch):
    seen = []

    class Reply:
        status_code, data = 200, {"shopping_results": [
            {"title": "MuscleBlaze Whey 1 kg", "source": "Amazon.in", "extracted_price": 2500, "immersive_product_page_token": "abc123=="},
            {"title": "No price", "source": "X"}]}

        def json(self):
            return self.data

    def get(url, params, timeout):
        seen.append(params)
        if isinstance(Reply.data, Exception):
            raise Reply.data
        return Reply()

    monkeypatch.setattr(config, "SERPAPI_KEY", "secret-serp-key")
    monkeypatch.setattr(find.httpx, "get", get)
    find._cache.clear(); find._used.update(n=0, public=0)
    Reply.seen = seen
    return Reply


def test_typed_name_needs_no_ai_and_same_search_is_free(client, serp):
    for _ in range(2):
        r = client.post("/api/find", json={"name": "muscleblaze whey 1kg"})
        assert r.status_code == 200 and [i["shop"] for i in r.json()["items"]] == ["Amazon.in"]
    assert len(serp.seen) == 1 and serp.seen[0]["gl"] == "in" and serp.seen[0]["engine"] == "google_shopping"


def test_key_never_leaks_and_limits_hold(client, serp, monkeypatch, capsys):
    serp.status_code, serp.data = 401, {"error": "Invalid API key: secret-serp-key"}
    r = client.post("/api/find", json={"name": "whey one"})
    assert r.status_code == 502 and "secret" not in r.text + capsys.readouterr().out
    serp.data = httpx.ConnectError("https://serpapi.com/?api_key=secret-serp-key")
    r = client.post("/api/find", json={"name": "whey two"})
    assert r.status_code == 502 and "secret" not in r.text + capsys.readouterr().out
    monkeypatch.setattr(config, "SEARCH_LIMIT", 2)
    assert client.post("/api/find", json={"name": "whey three"}).status_code == 429


def test_nothing_found_is_not_an_error(client, serp):
    serp.data = {"error": "Google hasn't returned any results for this query."}
    r = client.post("/api/find", json={"name": "zzzz"})
    assert r.status_code == 200 and r.json()["items"] == []


def test_code_is_needed_and_example_is_open(client, serp, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_CODE", "open-sesame")
    assert client.post("/api/photo", files={"photo": ("p.png", b"x", "image/png")}).status_code == 403
    assert not serp.seen
    monkeypatch.setattr(config, "SERPAPI_KEY", "")
    e = client.get("/api/find/example").json()
    assert [i["fits"] for i in e["items"]].count(True) == 3
    s = client.post("/api/find/stores", json={"token": e["items"][0]["token"], "example": True}).json()
    assert s["stores"][s["winner"]]["size"] == "4 kg" and s["by_unit"]
    o = s["options"][s["chosen"]]
    assert o["size"] == "1 kg" and o["stores"][o["winner"]]["shop"] == "FitBasket"
    assert client.post("/api/find", json={"name": "whey", "code": "open-sesame"}).status_code == 503


def test_visitors_can_type_without_a_code_but_only_a_few_times(client, serp, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_CODE", "open-sesame")
    monkeypatch.setattr(config, "PUBLIC_SEARCHES", 2)
    codes = [client.post("/api/find", json={"name": f"whey {i}", "code": "wrong"}).status_code for i in "abc"]
    assert codes == [200, 200, 429] and client.get("/api/config").json()["searches_left"] == 0
    assert client.post("/api/find", json={"name": "whey d", "code": "open-sesame"}).status_code == 200


def test_protein_in_one_scoop_is_not_the_pack_size():
    """From the first real search: it said the best shop was Rs 5,97,210 cheaper for 1 kg."""
    assert find.size_of("MuscleBlaze Biozyme Performance Whey, 25g Protein") is None
    assert find.size_of("Whey 25 g protein per scoop, 2 kg") == ("kg", Decimal(2))
    r = run(shop("Big", 11000, "Whey 4 kg"), shop("One", 3199, "Whey 1 kg"), shop("Two", 6000, "Whey 2 kg"),
            shop("Scoop", 14999, "Whey (25 g)"), shop("None", 5999, "Whey 25g protein"), title="Whey")
    assert r.stores[r.winner].shop == "Big" and r.stores[r.small].shop == "One" and r.saving == 449
    assert {s.shop for s in r.stores if not s.counts} == {"Scoop", "None"}


def test_each_pack_size_has_its_own_cheapest_shop():
    shops = [shop("A", 1300, "Whey 500 g", shipping_extracted=0), shop("B", 1250, "Whey 500g", shipping_extracted=0), shop("A", 2400, "Whey 1 kg", shipping_extracted=0),
             shop("C", 2300, "Whey 1 kg", shipping_extracted=150), shop("D", 9000, "Whey 4 kg"), shop("Scoop", 14999, "Whey (25 g)"), shop("Out", 1000, "Whey 500 g", details_and_offers=["Out of stock"])]
    r = find.compare({"product_results": {"title": "Whey", "stores": shops}}, "", "INR", "whey 1 kg")
    assert [o.size for o in r.options] == ["500 g", "1 kg", "4 kg"] and r.chosen == 1
    half, one, four = r.options
    assert half.stores[half.winner].shop == "B" and one.stores[one.winner].shop == "A"
    assert half.stores[-1].shop == "Out" and not half.stores[-1].counts
    assert four.winner is None and "Only D" in four.message
    assert "2 kg" in r.more and "1 kg" not in r.more
    assert find.compare({"product_results": {"title": "iPhone 18 Pro 256 GB", "stores": [shop("A", 9, "iPhone"), shop("B", 8, "iPhone")]}}, "", "INR").options == []


def test_a_missing_size_is_not_guessed():
    """From a real search: 1 kg at 3,099 was listed with 5,999, which were probably 2 kg packs that didn't say so."""
    r = run(shop("A", 3099, "Whey 1 kg"), shop("B", 3249, "Whey 1kg"), shop("C", 5999, "Whey"), shop("D", 5899, "Whey") | dict(link="https://d.example/whey-2-kg-chocolate?x=9kg"))
    assert [(o.size, [s.shop for s in o.stores]) for o in r.options] == [("1 kg", ["A", "B"]), ("2 kg", ["D"])]
    assert next(s for s in r.stores if s.shop == "C").warnings[-1] == "Pack size not shown"
    r = run(shop("A", 3099, "Whey"), shop("B", 5999, "Whey"), shop("C", 5999, "Whey"))
    assert "Check the pack size" in r.options[0].message


@pytest.mark.parametrize("link,want", [("https://a.example/p/whey-0-5-kg", "0.5"), ("https://a.example/whey-1-kg-2-2-lb/", "1"), ("https://a.example/p/itm77812", None)])
def test_size_in_the_link(link, want):
    got = find.size_in_link(link)
    assert got == (("kg", Decimal(want)) if want else None)


def test_another_size_stays_on_the_product(client, serp):
    """Titles and prices as in a real search for a 4 kg pack."""
    r = lambda t, s, p: {"title": t, "source": s, "extracted_price": p, "product_link": "https://www.google.com/x"}
    serp.data = {"shopping_results": [
        r("MuscleBlaze Biozyme Whey Protein PR", "Total Sport", 7274), r("MuscleBlaze Biozyme Performance Whey Protein Powder, 4kg (8.8lbs)", "desertcart.in", 43852),
        r("MuscleBlaze Biozyme Whey PR Choco fudge / 4 KG ( 13599 Rs )", "24gram", 13599), r("MuscleBlaze Biozyme Whey Protein PR 4 kg", "MB Official", 13999),
        r("MuscleBlaze Biozyme Whey Protein PR 4 kg & Creatine", "Flipkart", 9000), r("MuscleBlaze Biozyme Whey Protein PR 2 kg", "X", 6999)]}
    o = client.post("/api/find/size", json={"title": "MuscleBlaze Biozyme Whey Protein PR 1 kg", "size": "4 kg"}).json()
    assert [s["shop"] for s in o["stores"]] == ["24gram", "MB Official"] and o["winner"] == 0 and o["size"] == "4 kg"
    assert len(serp.seen) == 1 and serp.seen[0]["q"] == "MuscleBlaze Biozyme Whey Protein PR 4 kg"
    o = client.post("/api/find/size", json={"title": "MuscleBlaze Biozyme Whey Protein PR 1 kg", "size": "8 kg"}).json()
    assert o["stores"] == [] and "8 kg" in o["message"]
    assert client.post("/api/find/size", json={"title": "whey", "size": "9999 kg"}).status_code == 422


def test_every_shop_can_be_opened(client, serp, monkeypatch):
    serp.data = {"product_results": {"stores": [
        {"name": "24gram", "title": "Whey 1 kg", "link": "https://24gram.example/one"}, {"name": "24gram", "title": "Whey 2 kg", "link": "https://24gram.example/two"}]}}
    ask = lambda shop: client.post("/api/find/link", json={"token": "abc123", "shop": shop, "title": "Whey 2 kg"}).json()["link"]
    assert ask("24gram") == "https://24gram.example/two"
    assert ask("JioMart") == "https://www.google.com/search?q=JioMart+Whey+2+kg"
    find._cache.clear()
    monkeypatch.setattr(config, "SEARCH_LIMIT", 0)                           # no searches left: still a useful link
    assert ask("24gram").startswith("https://www.google.com/search")


@pytest.mark.parametrize("title,shown", [("Whey 8.8 lbs", "4 kg"), ("Whey 2.2 lb", "1 kg"), ("Whey 5 lb", "2.27 kg"), ("Whey 990 g", "1 kg"), ("Whey 907 g", "907 g"), ("Milk 200 ml", "200 ml")])
def test_sizes_are_shown_the_way_shops_write_them(title, shown):
    assert find._show(find.size_of(title)) == shown


def test_2_2_lb_is_priced_as_1_kg():
    r = run(shop("A", 2599, title="Whey 2.2 lb"), shop("B", 2700), title="Whey")
    assert r.stores[0].size == "1 kg" and r.stores[0].unit.price == 2599


def test_a_number_must_stand_alone():
    """A real search: 20 cubes (500 g) was mixed with 200 g packs, because "20" is inside "200gm"."""
    q = "Amul Pure Milk Cheese 20 Cubes"
    assert find.fit(q, "Amul Cheese Cube - 25gm X 20cubes 500gm") == ""
    assert "20" in find.fit(q, "Amul Processed Cheese Cubes 200gm") and find.fit(q, "Amul Processed Gouda Cheese Cubes 200 g (Carton)")
    assert find.fit("logitech g102 mouse", "Logitech G 102 Gaming Mouse 8000 DPI") == "" and find.fit("iphone 17", "Apple iPhone 17 256GB") == ""
    assert find.fit("iphone 17", "Apple iPhone 170 Case-free") != ""


@pytest.mark.parametrize("link, city", [("https://www.jiomart.com/p/groceries/x/599?source=fbads&city=Jabalpur&pin=482007", "Jabalpur"), ("https://a.in/x?city=NEW%20DELHI", "New Delhi"),
                                        ("https://a.in/x?city=<b>", ""), ("https://a.in/city/pune", ""), ("", "")])
def test_the_city_of_a_price(link, city):
    assert find.city_of(link) == city


def results(query, *titles):
    return find.items({"shopping_results": [dict(title=t, source=f"Shop {k}", extracted_price=100 + k, immersive_product_page_token=f"t{k}") for k, t in enumerate(titles)]}, query)


@pytest.mark.parametrize("query, titles, picked", [
    ("Amul Pure Milk Cheese 20 Cubes", ["Amul Processed Cheese Cubes 200gm", "Amul Cheese Cube - 25gm X 20cubes 500gm"], "Amul Cheese Cube - 25gm X 20cubes 500gm"),       # only one fits
    ("Heritage Nourish High Protein Paneer 240 g", ["Heritage Nourish Paneer 240 g", "Heritage Nourish High Protein Paneer 240 g", "Heritage Nourish High Protein Paneer 240 g Combo"], "Heritage Nourish High Protein Paneer 240 g"),
    ("Amul Pure Cheese Slices 200 g", ["Amul Cheese Block 200 g", "Amul Cheese Slices 200 g"], "Amul Cheese Slices 200 g"),
    ("Amul Milk Cheese Slices 200 g", ["Amul Milk Cheese Block 200 g", "Amul Milk Cheese Tin 200 g"], None),          # neither is the one: ask
    ("Tata Tea Gold 1 kg", ["Tata Tea Gold", "Tata Tea Gold Leaf"], None),                                             # no shop title says the size: ask
    ("Tata Tea Gold 1 kg", ["Tata Tea Premium 1 kg"], None), ("Tata Tea Gold", [], None)])
def test_the_product_that_is_clearly_meant(query, titles, picked):
    got = results(query, *titles)
    k = find.clear(query, got)
    assert (None if k is None else got[k].title) == picked


def test_shops_for_businesses_never_win():
    """A real search: Hyperpure, a supplier for restaurants, had the lowest paneer price."""
    raw = [dict(title="Amul Paneer 500 g", source=s, extracted_price=p) for s, p in (("Hyperpure", 178), ("Zepto", 255), ("IndiaMART", 90))]
    assert [(i.shop, i.price) for i in find.items({"shopping_results": raw}, "paneer 500 g")] == [("Zepto", 255)]
    stores = [dict(name=n, title="Amul Paneer 500 g", extracted_price=p, shipping_extracted=0, link=l) for n, p, l in
              (("Hyperpure", 178, "https://www.hyperpure.com/x"), ("Zepto", 255, "https://www.zepto.com/x"), ("BigBasket", 265, "https://www.bigbasket.com/x"))]
    s = find.compare({"product_results": {"title": "Amul Paneer 500 g", "stores": stores}}, "Amul Paneer 500 g", "INR", "paneer 500 g")
    assert s.stores[s.winner].shop == "Zepto" and not s.stores[-1].counts and s.stores[-1].warnings == ["Sells mainly to businesses"]
    for o in s.options:
        assert [x.shop for x in o.stores if x.counts] == ["Zepto", "BigBasket"]


def test_import_shops_dont_make_a_fair_price_look_fake():
    """A real search: a sunscreen for about 450 was left out, because Desertcart and Ubuy ask 2,400 and more."""
    rows = [("Hyphen", 449), ("Desertcart.ae", 2424), ("desertcart.in", 2600), ("Ubuy India", 2900), ("Ubuy", 3000)]
    data = {"product_results": {"title": "Hyphen SPF 50 Sunscreen 50 ml", "stores": [dict(name=n, title="Hyphen SPF 50 Sunscreen 50 ml", extracted_price=p, shipping_extracted=0, link="https://x.in/" + str(p)) for n, p in rows]}}
    s = find.compare(data, "", "INR")
    assert s.stores[s.winner].shop == "Hyphen" and not s.stores[0].low and "much cheaper" in s.message
    assert find.compare(data, "", "AED").stores[0].shop != "Hyphen"                             # at home in the UAE it is a normal shop
