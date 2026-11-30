"""Spoken questions, reminder approval, and follow-up questions."""

from app.db import query_one
from app.dialog import handle_text
from app.ledger import balance_of, today_credit, top_debtor, total_outstanding
from app.seed import seed_demo


def _say(text: str) -> dict:
    return handle_text(text)


def test_udhaar_without_rupaye_is_posted():
    result = _say("Sharma ji ko 500 udhaar")
    assert result["assistant_message"]["text"] == (
        "Naya khata Sharma ji. Sharma ji ke khate mein 500 jod diye, ab total 500"
    )
    assert result["parsed"]["intent"] == "credit"
    assert result["parsed"]["amount"] == 500
    assert balance_of(_id("Sharma ji")) == 500


def test_sample_credit_lands_on_one_thousand_one_fifty():
    seed_demo()
    result = _say("Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar")
    assert result["assistant_message"]["text"] == "Sharma ji ke khate mein 240 jod diye, ab total 1,150"
    assert "Cheeni" in result["understood"]
    assert "Fortune Tel" in result["understood"]


def test_payment_then_balance_query():
    seed_demo()
    _say("Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar")
    paid = _say("Sharma ji ne 500 de diye")
    assert paid["assistant_message"]["text"] == "Sharma ji se 500 jama kar diye, ab baaki 650"
    asked = _say("Sharma ji ka kitna baaki hai?")
    assert asked["assistant_message"]["text"] == "Sharma ji ka baaki 650 rupaye hai"


def test_today_and_top_queries_use_the_book():
    seed_demo()
    assert today_credit() == 220
    assert _say("Aaj kitna udhaar gaya?")["assistant_message"]["text"] == "Aaj 220 rupaye udhaar gaya"
    _say("Sharma ji ko 100 rupaye udhaar")
    assert _say("Aaj kitna udhaar gaya?")["assistant_message"]["text"] == "Aaj 320 rupaye udhaar gaya"
    top = _say("Sabse zyada kiska baaki hai?")
    assert top["assistant_message"]["text"] == "Sabse zyada baaki Gupta ji ka hai, 1,500 rupaye"
    assert top_debtor()["name"] == "Gupta ji"
    assert total_outstanding() == 3230
    assert _say("Kul kitna baaki hai?")["assistant_message"]["text"] == "Kul baaki 3,230 rupaye hai"


def test_total_after_seed_then_credit():
    seed_demo()
    assert total_outstanding() == 3130
    _say("Sharma ji ko 100 rupaye udhaar")
    assert total_outstanding() == 3230
    assert _say("Kul baaki kitna hai?")["assistant_message"]["text"] == "Kul baaki 3,230 rupaye hai"


def test_reminder_stays_draft_until_the_owner_sends_it():
    seed_demo()
    drafted = _say("Sharma ji ko yaad dila do")
    reminder = drafted["reminder"]
    assert reminder["status"] == "draft"
    assert "1,150" not in reminder["message"]
    assert "910" in reminder["message"]
    row = query_one("SELECT status FROM reminders WHERE id = ?", (reminder["reminder_id"],))
    assert row["status"] == "draft"

    from app.dialog import approve_reminder

    cancelled = approve_reminder(reminder["reminder_id"], send=False)
    assert cancelled["reminder"]["status"] == "cancelled"
    # Cancelling a draft does not touch the balance.
    again = _say("Sharma ji ko yaad dila do")
    sent = approve_reminder(again["reminder"]["reminder_id"], send=True)
    assert sent["reminder"]["status"] == "sent"
    # Sending twice does not create a second decision.
    repeat = approve_reminder(again["reminder"]["reminder_id"], send=True)
    assert repeat["assistant_message"] is None
    assert repeat["reminder"]["status"] == "sent"


def test_settled_customer_is_not_nudged():
    seed_demo()
    result = _say("Verma ji ko yaad dila do")
    assert result["reminder"] is None
    assert "zarurat nahi" in result["assistant_message"]["text"]


def test_followup_asks_name_then_saves():
    seed_demo()
    asked = _say("240 rupaye udhaar")
    assert asked["assistant_message"]["kind"] == "clarify"
    assert "naam" in asked["assistant_message"]["text"].lower() or "kis" in asked["assistant_message"]["text"].lower()
    saved = _say("Mehta ji")
    assert saved["assistant_message"]["text"] == "Naya khata Mehta ji. Mehta ji ke khate mein 240 jod diye, ab total 240"
    from app.ledger import resolve_customer

    assert resolve_customer("mehta")["status"] == "match"


def test_followup_asks_amount_and_keeps_the_item():
    seed_demo()
    asked = _say("Sharma ji ko cheeni udhaar")
    assert asked["assistant_message"]["text"] == "Kitne rupaye ka udhaar hai?"
    saved = _say("180")
    assert saved["assistant_message"]["text"] == "Sharma ji ke khate mein 180 jod diye, ab total 1,090"
    assert "Cheeni" in (saved["understood"] or "")


def test_unclear_type_is_a_question_not_a_guess():
    result = _say("500 rupaye")
    assert result["assistant_message"]["text"] == "Yeh udhaar hai ya jama?"
    assert query_one("SELECT COUNT(*) AS n FROM entries")["n"] == 0
    nxt = _say("jama")
    assert nxt["assistant_message"]["kind"] == "clarify"
    assert "kisne" in nxt["assistant_message"]["text"].lower()


def test_spoken_undo():
    seed_demo()
    _say("Ramesh ko 50 rupaye udhaar")
    assert balance_of(_id("Ramesh")) == 270
    undone = _say("last wala hata do")
    assert "Ramesh" in undone["assistant_message"]["text"]
    assert balance_of(_id("Ramesh")) == 220


def test_unknown_customer_query_does_not_create_a_khata():
    seed_demo()
    before = query_one("SELECT COUNT(*) AS n FROM customers")["n"]
    result = _say("Joshi ji ka kitna baaki hai?")
    assert "nahi mila" in result["assistant_message"]["text"]
    after = query_one("SELECT COUNT(*) AS n FROM customers")["n"]
    assert after == before


def _id(name: str) -> int:
    row = query_one("SELECT id FROM customers WHERE name = ?", (name,))
    assert row is not None
    return int(row["id"])
