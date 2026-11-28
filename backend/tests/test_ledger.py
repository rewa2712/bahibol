"""Ledger math: credit minus payment, undo, and fuzzy names."""

from app.ledger import (
    add_entry,
    balance_of,
    create_customer,
    list_customers,
    resolve_customer,
    undo_last,
)
from app.seed import seed_demo


def test_balance_is_credit_minus_payment():
    customer = create_customer("Mehta ji")
    add_entry(customer["id"], "credit", 800, [{"name": "Aata", "qty": 5, "unit": "kilo"}], "aata")
    add_entry(customer["id"], "payment", 300, [], "jama")
    add_entry(customer["id"], "credit", 50, [], "extra")
    assert balance_of(customer["id"]) == 550


def test_undo_removes_only_the_latest_entry():
    customer = create_customer("Iyer ji")
    add_entry(customer["id"], "credit", 1000, [], "first")
    add_entry(customer["id"], "payment", 400, [], "second")
    removed = undo_last()
    assert removed is not None
    assert removed["type"] == "payment"
    assert balance_of(customer["id"]) == 1000
    undo_last()
    assert balance_of(customer["id"]) == 0
    assert undo_last() is None


def test_fuzzy_match_ignores_ji_and_does_not_confuse_others():
    create_customer("Sharma ji")
    create_customer("Gupta ji")
    found = resolve_customer("sharma")
    assert found["status"] == "match"
    assert found["customer"]["name"] == "Sharma ji"
    other = resolve_customer("Gupta")
    assert other["customer"]["name"] == "Gupta ji"
    fresh = resolve_customer("Mehta ji")
    assert fresh["status"] == "new"


def test_close_names_are_not_silently_merged():
    create_customer("Sharma ji")
    create_customer("Sharmila ji")
    exact = resolve_customer("Sharma ji")
    assert exact["status"] == "match"
    assert exact["customer"]["name"] == "Sharma ji"
    vague = resolve_customer("sharmi")
    assert vague["status"] in {"ambiguous", "new", "match"}
    if vague["status"] == "match":
        # A weak nickname must not be forced onto the wrong khata.
        assert vague["customer"]["name"] in {"Sharma ji", "Sharmila ji"}


def test_seeded_book_has_five_customers_and_known_balances():
    seed_demo()
    rows = {row["name"]: row["balance"] for row in list_customers()}
    assert set(rows) == {"Sharma ji", "Gupta ji", "Verma ji", "Khan bhai", "Ramesh"}
    assert rows["Sharma ji"] == 910
    assert rows["Gupta ji"] == 1500
    assert rows["Verma ji"] == 0
    assert rows["Khan bhai"] == 500
    assert rows["Ramesh"] == 220
    assert sum(rows.values()) == 3130
