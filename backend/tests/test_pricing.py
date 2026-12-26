"""The maths and the product check, with the real numbers from Amazon and Flipkart that started this project."""
from decimal import Decimal as D

from app.match import compare
from app.models import Amount, Fee, Match, Offer, Shot
from app.pricing import table

SAME = Match(verdict="same")


def amt(v, status="confirmed"):
    return Amount(value=D(str(v)), status=status)


def card(bank, v=None, **k):
    return Offer(label=f"{bank} credit card", bank=bank, pay="credit_card", amount=amt(v) if v else None, **k)


def shot(shop, price, **k):
    return Shot(shop=shop, currency=k.pop("currency", "INR"), product=k.pop("product", {"brand": "Apple", "model": "iPhone 18 Pro", "storage": "256 GB"}),
                price=amt(price), delivery=k.pop("delivery", amt(0)), **k)


def rows(*shots, match=SAME, accepted=False):
    return {r.key: r for r in table(list(shots), match, accepted)}


def iphone():
    amazon = shot("Amazon", 160990)
    flipkart = shot("Flipkart", 164900, fees=[Fee(label="Protect Promise Fee", amount=amt(299))],
                    offers=[card("Flipkart Axis", 7000), card("SBI", 4000), card("ICICI", 4000),
                            Offer(label="Exchange", kind="exchange", amount=amt(80150), up_to=True)])
    return amazon, flipkart


def test_the_winner_changes_with_the_way_of_paying():
    r = rows(*iphone())
    assert (r["upi"].winner, r["upi"].saving) == (0, D(4209))
    assert (r["credit_card:sbi"].winner, r["credit_card:sbi"].saving) == (0, D(209))      # only because of the small fee
    assert (r["credit_card:flipkartaxis"].winner, r["credit_card:flipkartaxis"].saving) == (1, D(2791))


def test_exchange_is_never_counted_and_reasons_are_given():
    t = rows(*iphone())["upi"].totals[1]
    assert t.total == D(165199)
    assert any("old item" in s for s in t.skipped) and any("SBI credit card" in s for s in t.skipped)


def test_cashback_is_shown_but_not_taken_off_and_unclear_is_not_used():
    s = shot("A", 1000, offers=[card("SBI", 100, timing="later"), card("Axis", 50, timing="unclear")])
    r = rows(s, shot("B", 1000))
    t = r["credit_card:sbi"].totals[0]
    assert t.total == D(1000) and t.later[0].value == D(100)
    t = r["credit_card:axis"].totals[0]
    assert t.total == D(1000) and any("doesn't say clearly" in x for x in t.skipped)


def test_percent_cap_minimum_spend_and_up_to():
    s = shot("A", 40000, offers=[card("SBI", percent=D(10), cap=D(1500)), card("HDFC", 2000, min_spend=D(50000)), card("Citi", 900, up_to=True), card("Kotak", percent=D(5))])
    r = rows(s, shot("B", 50000))
    assert r["credit_card:sbi"].totals[0].total == D(38500)
    assert r["credit_card:kotak"].totals[0].total == D(38000)
    t = r["credit_card:hdfc"].totals[0]
    assert t.total == D(40000) and any("50,000" in x for x in t.skipped)
    assert r["credit_card:citi"].totals[0].total == D(40000)


def test_payment_offers_do_not_add_up_but_a_coupon_for_everyone_does():
    s = shot("A", 1000, offers=[card("SBI", 100), card("SBI", 60), Offer(label="Coupon", kind="coupon", amount=amt(50))])
    t = rows(s, shot("B", 1000))["credit_card:sbi"].totals[0]
    assert t.total == D(850) and any("only one payment offer" in x for x in t.skipped)


def test_cod_fee_only_for_cod_and_emi_offers_need_emi():
    s = shot("A", 1000, fees=[Fee(label="COD fee", amount=amt(40), pay="cash_on_delivery")], offers=[Offer(label="EMI offer", pay="emi", amount=amt(300))])
    r = rows(s, shot("B", 1020))
    assert r["cash_on_delivery"].totals[0].total == D(1040) and r["cash_on_delivery"].winner == 1
    assert r["upi"].totals[0].total == D(1000) and any("EMI" in x for x in r["upi"].totals[0].skipped)


def test_no_winner_without_a_fair_comparison():
    a, b = shot("A", 100), shot("B", 90)
    assert rows(a, b, match=Match(verdict="different"))["any"].winner is None
    assert rows(a, b, match=Match(verdict="unsure"))["any"].winner is None
    assert rows(a, b, match=Match(verdict="unsure"), accepted=True)["any"].winner == 1
    assert rows(a, shot("B", 90, currency="USD"))["any"].winner is None
    assert rows(a)["any"].winner is None
    assert rows(a, shot("B", 100))["any"].message == "Same price"
    missing = shot("B", 90)
    missing.price.value = None
    assert rows(a, missing)["any"].winner is None


def test_unproved_numbers_and_missing_delivery_are_flagged():
    a, b = shot("A", 100), shot("B", 90)
    b.price.status = "check"
    r = rows(a, b)["any"]
    assert r.winner is None and "Check" in r.message
    r = rows(shot("A", 100, delivery=None), shot("B", 90))["any"]
    assert r.winner == 1 and r.message and r.totals[0].notes and not r.totals[0].sure


def verdict(a, b):
    return compare([shot("A", 1, product=a), shot("B", 1, product=b)]).verdict


def test_product_check():
    p = {"brand": "Apple", "model": "iPhone 18 Pro", "storage": "256 GB"}
    assert verdict(p, {**p, "storage": "256GB"}) == "same"
    assert verdict(p, {**p, "model": "iPhone 18 Pro Max"}) == "different"
    assert verdict(p, {**p, "storage": "512 GB"}) == "different"
    assert verdict({**p, "colour": "Black"}, {**p, "colour": "Burgundy"}) == "colour"
    assert verdict(p, {**p, "storage": None}) == "unsure"
    assert verdict({"brand": "Boldfit"}, {"brand": "Boldfit", "model": "Velocity"}) == "unsure"       # the two shoes
    assert verdict({"brand": "Boldfit"}, {"brand": "Lakhani", "model": "BOLD"}) == "different"
    assert verdict({"brand": "Apple", "model": "MacBook Air M5"}, {"brand": "Apple", "model": "MacBook M5"}) == "different"
