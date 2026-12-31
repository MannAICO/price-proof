"""Facts about shops. The register of web addresses is a pretend one here, with answers like the real ones."""
from datetime import date

import httpx
import pytest

from app import find, trust


@pytest.mark.parametrize("link,site", [
    ("https://www.healthxp.in/p/1", "healthxp.in"), ("https://luxury.tatacliq.com/x", "tatacliq.com"), ("https://shop.abc.co.in/x?y=1", "abc.co.in"),
    ("https://my-shop.myshopify.com/p", ""), ("https://www.google.com/search?q=x", ""), ("https://amazon.in@evil.com/x", ""), ("https://10.0.0.1/x", ""), ("", "")])
def test_site_of(link, site):
    assert trust.site_of(link) == site


def test_the_address_decides_not_the_name():
    assert trust.big("Amazon.in", "amazon.in") and trust.big("Amazon.in", "")
    assert not trust.big("Amazon.in", "amazon-offers.shop")


@pytest.fixture
def register(monkeypatch):
    trust._cache.clear()
    asked = []

    class Reply:
        status_code, body = 200, {"events": [{"eventAction": "expiration", "eventDate": "2027-04-21T12:47:35.684Z"},
                                             {"eventAction": "registration", "eventDate": "2017-04-21T12:47:35.684Z"}]}

        def json(self):
            return self.body

    def get(url, **k):
        asked.append(url)
        if isinstance(Reply.body, Exception):
            raise Reply.body
        return Reply()

    monkeypatch.setattr(trust.httpx, "get", get)
    Reply.asked = asked
    return Reply


def test_age_comes_from_the_register_and_is_remembered(client, register):
    for _ in range(2):
        assert client.post("/api/find/trust", json={"sites": ["healthxp.in", "shop.zz"]}).json() == {"healthxp.in": "2017-04-21", "shop.zz": None}
    assert register.asked == ["https://rdap.nixiregistry.in/rdap/domain/healthxp.in"]


def test_a_register_that_fails_is_unknown_and_asked_again(register):
    register.body = httpx.ConnectError("no")
    assert trust.since("a.in") is None and trust.since("a.in") is None and len(register.asked) == 2
    register.body, register.status_code = {}, 429
    assert trust.since("a.in") is None
    register.body, register.status_code = {"events": [{"eventAction": "registration", "eventDate": "2999-01-01T00:00:00Z"}]}, 200
    assert trust.since("b.in") is None


def test_only_plain_addresses_are_accepted(client, register):
    for bad in ("localhost", "a.in/../x", "http://a.in", "10.0.0.1", "a.in?x", "a..in"):
        assert client.post("/api/find/trust", json={"sites": [bad]}).status_code == 422
    assert client.post("/api/find/trust", json={"sites": ["a.in"] * 16}).status_code == 422
    assert not register.asked


def test_price_far_below_the_others():
    """The real 4 kg list: 11,000 when the others asked 13,522 to 14,999."""
    prices = [("Nutrinol", 11000), ("Nutri world", 13522.86), ("HealthXP", 14199), ("Kogland", 14880), ("Amazon.in", 14999), ("Broadway", 14999), ("Tata", 15098)]
    r = find.compare({"product_results": {"title": "Whey 4 kg", "stores": [
        {"name": n, "title": "Whey 4 kg", "extracted_price": p, "link": "https://www.amazon.in/x" if n == "Amazon.in" else "https://x.example/"} for n, p in prices]}}, "", "INR")
    assert [s.shop for s in r.stores if s.low] == ["Nutrinol"] and [s.shop for s in r.options[0].stores if s.low] == ["Nutrinol"]
    assert [s.shop for s in r.stores if s.big] == ["Amazon.in"]


def test_lowest_price_far_below_the_next_one():
    ask = lambda *p: [s.low for s in find.compare({"product_results": {"title": "Whey 4 kg", "stores": [
        {"name": f"S{i}", "title": "Whey 4 kg", "extracted_price": x} for i, x in enumerate(p)]}}, "", "INR").stores]
    assert ask(11000, 13522, 14000, 14199, 14999) == [True, False, False, False, False]
    assert not any(ask(6499, 6999, 7066, 7499, 7574, 7599, 7799))            # the real 2 kg list: ordinary prices
    assert not any(ask(11000, 13522))


def test_example_shows_a_new_shop_and_a_known_one(client):
    s = client.post("/api/find/stores", json={"token": "example-1", "example": True}).json()
    o = s["options"][s["chosen"]]["stores"]
    assert [(x["shop"], x["big"]) for x in o[:2]] == [("FitBasket", False), ("Kartwise", True)]
    age = client.post("/api/find/trust", json={"sites": ["fitbasket.example"]}).json()["fitbasket.example"]
    assert (date.today() - date.fromisoformat(age)).days == 70


def test_the_same_offer_is_listed_once():
    """From a real search: Nykaa Man was listed twice at the same price."""
    s = lambda n, p: {"name": n, "title": "Whey 1 kg", "extracted_price": p, "link": "https://www.nykaaman.com/x"}
    r = find.compare({"product_results": {"title": "Whey 1 kg", "stores": [s("Nykaa Man", 3799), s("Nykaa Man", 3799), s("Nykaa Man", 3899), s("Truemeds", 3599)]}}, "", "INR")
    assert [(x.shop, int(x.price)) for x in r.stores] == [("Truemeds", 3599), ("Nykaa Man", 3799), ("Nykaa Man", 3899)] and r.stores[1].big


def test_an_official_shop_of_a_known_name():
    assert trust.big("HealthKart Official", "") and trust.big("MuscleBlaze Official Store", "") and not trust.big("HealthKart Official", "health-kart.shop")
    assert not trust.big("Official Deals", "")


@pytest.mark.parametrize("site, name", [("zepto.com", "Zepto"), ("", "Zepto"), ("", "blinkit.com"), ("blinkit.com", "blinkit.com"), ("", "bigbasket.com")])
def test_the_big_grocery_shops_are_well_known(site, name):
    assert trust.big(name, site) and not trust.big(name, "zepto-offers.shop")
