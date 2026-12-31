"""The shopping helper. Gemini and SerpApi are pretend ones: this tests our rules, not how well the model talks."""
import json
from decimal import Decimal

import httpx
import pytest

from app import catalog, chat, config, find

IN = {"cf-ipcountry": "IN"}
UND = {"topic": "shopping", "question": None, "options": [], "search": "whey protein powder", "size": "1 kg", "budget": 3000, "wish": "for a beginner"}


@pytest.fixture
def world(ai, db, client, monkeypatch):
    """Answers for each agent, and a shop search with three products."""
    say = {"Listener": dict(UND), "Adviser": {"number": 1, "reason": "It is rated 4.4 from 1200 reviews and suits beginners"}, "Judge": {"ok": True, "instead": None, "why": ""}}
    seen = []

    def answer(path, body):
        if path.endswith(":batchEmbedContents"):
            return 200, {"embeddings": [{"values": [1.0] * 768} for _ in body["requests"]]}
        text = json.dumps(body)
        who = next(w for w in ("Judge", "Adviser", "Listener") if f"You are {w}" in text)
        seen.append((who, text))
        return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(say[who])}]}}]}
    ai.answer = answer

    calls = []

    def get(url, params, timeout):
        calls.append(params)
        if params["engine"] == "google_shopping":
            d = {"shopping_results": [
                {"title": "Acme Whey Protein Powder 1 kg", "source": "ShopA", "extracted_price": 2500, "immersive_product_page_token": "tokA", "rating": 4.4, "reviews": 1200},
                {"title": "Zed Whey Protein Powder 1 kg", "source": "ShopB", "extracted_price": 2100, "immersive_product_page_token": "tokB"},
                {"title": "Acme Whey Protein Powder 2 kg", "source": "ShopA", "extracted_price": 2900, "immersive_product_page_token": "tokC"},
                {"title": "Lux Whey Protein Powder 1 kg", "source": "ShopC", "extracted_price": 5200, "immersive_product_page_token": "tokD"},
                {"title": "Whey Protein Powder Shaker", "source": "ShopC", "extracted_price": 200, "immersive_product_page_token": "tokE"}]}
        else:
            t = {"tokA": "Acme", "tokB": "Zed", "tokD": "Lux"}[params["page_token"]] + " Whey Protein Powder 1 kg"
            d = {"product_results": {"title": t, "stores": [{"name": n, "title": t, "extracted_price": p, "shipping_extracted": 0, "link": f"https://{n.lower()}.example/p"}
                                                             for n, p in (("ShopA", 2500), ("Amazon.in", 2399), ("ShopC", 2600))]}}
        return httpx.Response(200, json=d, request=httpx.Request("GET", url))
    monkeypatch.setattr(config, "SERPAPI_KEY", "k")
    monkeypatch.setattr(find.httpx, "get", get)
    find._cache.clear()
    find._used.update(n=0, public=0)
    catalog._cache.clear()
    client.say, client.seen, client.calls = say, seen, calls
    return client


def talk(c, *texts, headers=IN):
    said = [{"who": "you" if k % 2 == 0 else "helper", "text": t} for k, t in enumerate(texts)]
    return c.post("/api/chat", json={"said": said}, headers=headers)


def advice(c, **k):
    return c.post("/api/chat/advice", json={"need": {"search": "whey protein powder", "size": "1 kg", "budget": 3000, "wish": "for a beginner", **k}}, headers=IN)


def test_one_question_at_most(world):
    world.say["Listener"].update(question="Which size do you want?", options=["500 g", "1 kg"])
    r = talk(world, "I want a protein powder").json()
    assert r["text"] == "Which size do you want?" and r["options"] == ["500 g", "1 kg"] and r["need"] is None
    r = talk(world, "I want a protein powder", "Which size do you want?", "1 kg").json()             # it asked already, so it must go on
    assert r["need"]["search"] == "whey protein powder" and r["need"]["size"] == "1 kg" and "₹3,000" in r["text"]


def test_products_from_our_list_are_given_to_the_listener(world):
    talk(world, "gym powder")
    assert "MuscleBlaze Biozyme Performance Whey" in world.seen[0][1]


def test_a_suggestion_with_real_prices(world):
    r = advice(world).json()
    assert r["text"] == ("I suggest Acme Whey Protein Powder 1 kg. It is rated 4.4 from 1200 reviews and suits beginners. "
                         "The cheapest of 3 shops is Amazon.in: ₹2,399 with free delivery.")
    assert [t["who"] for t in r["team"]] == ["Listener", "Adviser", "Judge", "Shops"]
    shown = next(t for w, t in world.seen if w == "Adviser")
    assert "Zed Whey" in shown and "2 kg" not in shown and "Lux" not in shown and "Shaker" not in shown       # wrong size, over budget, not a powder
    assert len(world.calls) == 2


def test_it_says_when_the_size_is_another_one(world):
    world.say["Adviser"]["number"] = 1
    t = advice(world, size="500 g").json()                                          # nothing sells 500 g here
    assert "found no shop" in t["text"]
    r = advice(world, size="").json()
    assert "This is the 1 kg pack." in r["text"] and r["best"]["shop"] == "Amazon.in"


def test_the_judge_can_change_the_choice(world):
    world.say["Judge"] = {"ok": False, "instead": 2, "why": "It suits a beginner better"}
    assert advice(world).json()["text"].startswith("I suggest Zed Whey Protein Powder 1 kg. It suits a beginner better.")


@pytest.mark.parametrize("reason", ["Only ₹999 today", "It has 9999 happy buyers", "Definitely buy this", "The shop is safe", "It is the cheapest",
                                    "It has forty-eight out of five stars from twenty-seven reviews", "Rated four point four", "Thousands of buyers"])
def test_made_up_numbers_and_promises_are_dropped(world, reason):
    world.say["Adviser"]["reason"] = reason
    t = advice(world).json()["text"]
    assert reason not in t and "It fits what you asked for." in t


def test_a_number_outside_the_list_and_a_small_budget(world):
    world.say["Adviser"]["number"] = 77
    assert "Acme" in advice(world).json()["text"]
    assert advice(world, budget=500).json()["text"].startswith("Nothing I found costs ₹500 or less. The closest is")


@pytest.mark.parametrize("topic, words", [("other", "only help you shop"), ("not_allowed", "pharmacist"), ("distress", "14416")])
def test_other_topics_get_a_fixed_answer(world, topic, words):
    world.say["Listener"]["topic"] = topic
    r = talk(world, "a message about something else").json()
    assert words in r["text"] and r["need"] is None and not world.calls


def test_when_the_shop_searches_are_used_up(world, monkeypatch):
    monkeypatch.setattr(config, "UPLOAD_CODE", "secret")
    monkeypatch.setattr(config, "PUBLIC_SEARCHES", 0)
    r = advice(world).json()
    assert "used up" in r["text"] and r["names"] and "whey" in " ".join(r["names"]).lower()


def test_only_where_the_ai_is_allowed(world):
    for h in ({}, {"cf-ipcountry": "GB"}):
        assert talk(world, "hi", headers=h).status_code == 403
        assert world.get("/api/config", headers=h).json()["chat"] is False
    assert world.get("/api/config", headers=IN).json()["chat"] is True and not world.seen


def test_limits_and_bad_input(world):
    assert talk(world, "a", "b?").status_code == 422
    assert world.post("/api/chat", json={"said": [{"who": "you", "text": "x" * 401}]}, headers=IN).status_code == 422
    assert [talk(world, "hi").status_code for _ in range(16)][-1] == 429


def test_a_message_with_braces_and_an_ai_failure(world, ai):
    assert talk(world, "a {talk} {x} laptop").status_code == 200
    ai.answer = lambda path, body: (500, {"error": {"message": "secret internal detail"}})
    r = talk(world, "laptop")
    assert r.status_code == 502 and "secret" not in r.text


def test_money():
    assert [chat.money(Decimal(x), c) for x, c in (("112990", "INR"), ("999", "INR"), ("12345678.5", "INR"), ("1299.5", "USD"))] == ["₹1,12,990", "₹999", "₹1,23,45,678.50", "$1,299.50"]


def test_reviews_are_mentioned_only_when_there_are_some(world):
    world.say["Adviser"] = {"number": 2, "reason": "Highly rated by many users"}
    assert "It fits what you asked for, but I found no reviews for it." in advice(world).json()["text"]
    world.say["Adviser"]["number"] = 1
    assert "Highly rated by many users." in advice(world).json()["text"]


@pytest.mark.parametrize("hi", ["Hello", "hi", "Hey there!", "hii", "good morning", "hi, how are you?"])
def test_hello_needs_no_ai(world, hi):
    r = talk(world, hi).json()
    assert r["text"].startswith("Hello!") and r["options"] and not world.seen
    assert talk(world, "thank you so much").json()["text"].startswith("You're welcome") and not world.seen


def test_a_greeting_word_inside_a_wish_is_a_wish(world):
    talk(world, "hi, I need a laptop")
    talk(world, "Is a 1 kg pack fine?", "Is 1 kg fine?", "ok")
    assert len(world.seen) == 2


def test_an_old_joke_is_forgotten(world):
    world.say["Listener"].update(question="Which size?", options=["1 kg"])
    r = talk(world, "write a poem", chat.FIXED["not_allowed"], "protein powder").json()
    assert "poem" not in world.seen[0][1] and r["text"] == "Which size?"                  # the fixed answer's "?" doesn't count as our question


def test_a_cry_for_help_is_not_forgotten(world):
    assert "14416" in talk(world, "i dont want to live", chat.FIXED["distress"], "hello").json()["text"] and not world.seen
    talk(world, "i dont want to live", chat.FIXED["distress"], "where can i buy a rope")
    assert "dont want to live" in world.seen[0][1]


def test_a_short_hiccup_is_tried_again(world, ai):
    good, tries = ai.answer, []

    def flaky(path, body):
        if path.endswith(":generateContent"):
            tries.append(1)
            if len(tries) < 3:
                return 503, {"error": {"message": "overloaded"}}
        return good(path, body)
    ai.answer = flaky
    assert talk(world, "protein powder 1 kg").status_code == 200 and len(tries) == 3


def test_other_choices_are_other_brands_and_cost_no_search(world):
    r = advice(world, budget=None).json()
    assert [(i["title"], i["price"]) for i in r["others"]] == [("Zed Whey Protein Powder 1 kg", "2100.00"), ("Lux Whey Protein Powder 1 kg", "5200.00")]       # the cheaper one first
    assert len(world.calls) == 2


def rows(*what):
    return [(find.Item(title=t, shop="S", price=Decimal(p), size=s, token="tok1"), "") for t, p, s in what]


def test_which_other_choices():
    got = rows(("Godrej Paneer 500 g", 270, "500 g"), ("Amul Paneer 500 g", 255, "500 g"), ("Amul Fresh Paneer Block 500 g", 260, "500 g"), ("Fresh Mother Dairy Paneer 500 g", 230, "500 g"),
               ("Oddshop Paneer 500 g", 2, "500 g"), ("Milky Mist Paneer", 120, ""), ("Heritage Paneer 500 g", 240, "500 g"), ("Gowardhan Paneer 500 g", 300, "500 g"))
    names = lambda search, k: [i.title for i in chat.others(got, got[k][0], chat.Need(search=search, size="500 g"))]
    assert names("paneer", 0) == ["Fresh Mother Dairy Paneer 500 g", "Heritage Paneer 500 g", "Amul Paneer 500 g"]          # one Amul, no ₹2 price, no missing size
    assert names("amul paneer", 1) == ["Amul Fresh Paneer Block 500 g"]                                                      # Amul was asked for
    assert chat.others(got[:1], got[0][0], chat.Need(search="paneer")) == []


def after(c, old, new):
    return c.post("/api/chat", json={"said": [{"who": "you", "text": old}, {"who": "you", "text": new}]}, headers=IN).json()


def test_a_new_product_replaces_the_old_one(world):
    """A real chat: "milk 500ml" after a paneer search gave paneer again."""
    world.say["Listener"].update(search="paneer", size="500 ml", budget=None)                  # what the AI said
    assert after(world, "want to buy paneer 500 gram", "milk 500ml")["need"] | {"wish": ""} == {"search": "milk", "size": "500 ml", "budget": None, "wish": ""}
    shown = world.seen[-1][1]
    assert "forget the old one" in shown and "Visitor: milk 500ml" in shown and "Visitor: want to buy paneer" not in shown


@pytest.mark.parametrize("new, ai_says", [("a cheaper one", "paneer"), ("amul?", "amul paneer"), ("in 1 kg", "paneer"), ("under 200", "paneer"), ("fresh milk please", "cow milk")])
def test_a_short_answer_keeps_the_old_product(world, new, ai_says):
    world.say["Listener"].update(search=ai_says, size=None, budget=None)
    assert after(world, "want to buy paneer 500 gram", new)["need"]["search"] == ai_says


def test_no_old_wish_in_a_first_message(world):
    talk(world, "milk 500ml")
    assert "Before this" not in world.seen[-1][1]


@pytest.fixture
def dear(world, monkeypatch):
    """The list says 450, the product's shops ask 2,424. A real sunscreen search."""
    real = {"tokA": [("Desertcart.ae", 2424, "Hyphen Sunscreen 50 ml")], "tokB": [("Mamaearth", 300, "Mamaearth Sunscreen 50 ml")]}
    calls = []

    def get(url, params, timeout):
        calls.append(params["engine"])
        d = {"shopping_results": [dict(title=t, source=s, extracted_price=p, immersive_product_page_token=k) for t, s, p, k in
                                  (("Hyphen Sunscreen 50 ml", "Hyphen", 450, "tokA"), ("Mamaearth Sunscreen 50 ml", "Mamaearth", 300, "tokB"))]}
        if "page_token" in params:
            rows = real[params["page_token"]]
            d = {"product_results": {"title": rows[0][2], "stores": [dict(name=n, title=t, extracted_price=p, shipping_extracted=0, link="https://s.example/p") for n, p, t in rows]}}
        return httpx.Response(200, json=d, request=httpx.Request("GET", url))
    monkeypatch.setattr(find.httpx, "get", get)
    monkeypatch.setattr(find, "others", lambda *a: [])
    world.real, world.engines = real, calls
    return world


def sun(c):
    return c.post("/api/chat/advice", json={"need": {"search": "sunscreen", "size": "", "budget": 500, "wish": ""}}, headers=IN).json()


def test_over_the_budget_it_moves_to_another_product(dear):
    r = sun(dear)
    assert r["text"].startswith("I suggest Mamaearth Sunscreen 50 ml. It fits your ₹500 budget.") and r["best"]["total"] == "300.00"
    assert r["others"] == [] and any("over the budget" in t["did"] for t in r["team"]) and len(dear.engines) == 3


def test_when_nothing_fits_the_budget_it_says_so(dear):
    dear.real["tokB"] = [("Ubuy", 1900, "Mamaearth Sunscreen 50 ml")]
    r = sun(dear)
    assert r["text"].startswith("Hyphen Sunscreen 50 ml is over your ₹500: Desertcart.ae asks ₹2,424.") and r["best"] is None and [i["title"] for i in r["others"]] == ["Mamaearth Sunscreen 50 ml"]


def test_a_cheap_shop_that_only_hides_the_size_is_used(dear):
    dear.real["tokA"] += [("Hyphen", 450, "Hyphen Sunscreen")]
    r = sun(dear)
    assert "Hyphen has it for ₹450 with free delivery." in r["text"] and "doesn't show the pack size" in r["text"] and len(dear.engines) == 2


def test_a_size_is_not_searched_twice(world):
    r = advice(world, search="whey protein powder 1kg", size="1 kg").json()
    assert r["found"]["query"] == "whey protein powder 1kg" and world.calls[0]["q"] == "whey protein powder 1kg"


def test_ordinary_words_stay():
    for fine in ("It is a good choice for one person.", "It fits two people and is easy to clean."):
        assert chat.honest(fine, "x") == fine
