"""Same price in two shops, and different versions of one product."""
import pytest

from app import find


def run(*rows):
    stores = [{"name": n, "title": t, "extracted_price": p, "link": "", **({} if d is None else {"shipping_extracted": d})} for n, t, p, d in rows]
    return find.compare({"product_results": {"title": "Acme Book Laptop", "stores": stores}}, "", "INR")


def test_same_price_but_only_one_shows_delivery():
    r = run(("Syga", "Acme Book", 112990, None), ("Amazon.in", "Acme Book", 112990, 0), ("C", "Acme Book", 120000, 0))
    assert r.winner == 0 and r.stores[0].shop == "Amazon.in" and "not its delivery cost" in r.message


def test_a_real_tie_names_both():
    r = run(("A", "Acme Book", 1000, 0), ("B", "Acme Book", 1000, 0))
    assert r.winner == 0 and r.message == "A and B cost the same."


@pytest.mark.parametrize("title, spec", [("Acme 16GB/512GB SSD", "16 GB, 512 GB"), ("Acme 8/256GB", "8 GB, 256 GB"), ("Acme 16 GB RAM 1TB SSD", "16 GB, 1 TB"),
                                         ("Acme 5G phone", ""), ("Acme Book 14 inch", "")])
def test_spec(title, spec):
    assert find.spec_of(title) == spec


def test_different_storage_is_pointed_out():
    assert "different versions" in run(("A", "Acme 16GB 512GB", 1000, 0), ("B", "Acme 16GB 1TB", 1100, 0)).versions
    assert run(("A", "Acme 16GB 512GB", 1000, 0), ("B", "Acme 512GB", 1100, 0)).versions == ""


def test_prices_far_apart_are_pointed_out():
    assert "far apart" in run(("A", "Acme", 1000, 0), ("B", "Acme", 1100, 0), ("C", "Acme", 1600, 0)).versions
    assert run(("A", "Acme", 1000, 0), ("B", "Acme", 1100, 0), ("C", "Acme", 1200, 0)).versions == ""


def test_a_well_known_shop_wins_an_equal_price():
    r = run(("Nutrabay", "Acme", 1199, 0), ("Amazon.in", "Acme", 1199, 0), ("C", "Acme", 1300, 0))
    assert r.stores[0].shop == "Amazon.in" and r.message == "Amazon.in and Nutrabay cost the same."
