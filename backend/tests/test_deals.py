"""The discount check: a claimed discount next to what other shops ask today."""
from app import find


def run(*rows, title="Acme Whey Protein 1 kg"):
    stores = [{"name": n, "title": title, "extracted_price": p, "shipping_extracted": 0, "link": "", **({"extracted_original_price": w} if w else {})}
              for n, p, w in rows]
    r = find.compare({"product_results": {"title": title, "stores": stores}}, title, "INR")
    return {s.shop: s for s in r.stores}


def test_a_big_discount_at_the_usual_price():
    s = run(("Loud", 2499, 4999), ("A", 2499, None), ("B", 2450, None), ("C", 2550, None), ("D", 2900, None))["Loud"]
    assert s.off == 50 and (s.deal.others, s.deal.same, s.deal.below) == (4, 3, 1)


def test_a_discount_that_is_really_lower():
    s = run(("Good", 2000, 2500), ("A", 2500, None), ("B", 2450, None), ("C", 2550, None))["Good"]
    assert s.off == 20 and s.deal.same == 0 and s.deal.below == 20


def test_too_few_shops_means_no_answer():
    s = run(("Loud", 2499, 4999), ("A", 2499, None), ("B", 2450, None))["Loud"]
    assert s.off == 50 and s.deal is None


def test_one_shop_listed_twice_counts_once():
    s = run(("Loud", 2499, 4999), ("A", 2499, None), ("A", 2480, None), ("B", 2450, None))["Loud"]
    assert s.deal is None


def test_nonsense_old_prices_are_ignored():
    d = run(("Lower", 2499, 2000), ("Huge", 2500, 999999), ("Same", 2450, 2450), ("A", 2460, None))
    assert all(d[n].was is None and d[n].deal is None for n in ("Lower", "Huge", "Same"))


def test_other_sizes_are_not_compared():
    rows = [("Loud", "1 kg", 2499, 4999), ("A", "1 kg", 2499, None), ("B", "2 kg", 4400, None), ("C", "2 kg", 4300, None), ("D", "2 kg", 4500, None)]
    stores = [{"name": n, "title": f"Acme Whey Protein {z}", "extracted_price": p, "extracted_original_price": w, "link": ""} for n, z, p, w in rows]
    r = find.compare({"product_results": {"title": "Acme Whey Protein 1 kg", "stores": stores}}, "", "INR")
    assert all(s.deal is None for s in r.stores)


def test_products_without_a_size_work_too():
    s = run(("Loud", 999, 1999), ("A", 999, None), ("B", 989, None), ("C", 1010, None), title="Acme Earbuds")["Loud"]
    assert s.deal.same == 3


def test_the_example_shows_both_kinds():
    r = find.example("example-1")
    one = next(o for o in r.options if o.size == "1 kg")
    d = {s.shop: s.deal for s in one.stores}
    assert d["FitBasket"].same == 0 and d["FitBasket"].below > 5
    assert d["UrbanCart"].same >= 2 and d["UrbanCart"].below == 0
    assert {s.shop: s.deal for s in r.stores if s.size == "1 kg"}["UrbanCart"] == d["UrbanCart"]
