"""The demo parser must understand the shop phrases and refuse to guess."""

from app.numbers import format_inr, hindi_amount, words_to_number
from app.parser import parse_hinglish


def test_credit_with_items_and_amount():
    parsed = parse_hinglish("Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar")
    assert parsed.intent == "credit"
    assert parsed.customer == "Sharma ji"
    assert parsed.amount == 240
    assert parsed.missing == []
    assert parsed.items == [
        {"name": "Cheeni", "qty": 2.0, "unit": "kilo"},
        {"name": "Fortune Tel", "qty": 1.0, "unit": None},
    ]


def test_payment_sentence():
    parsed = parse_hinglish("Sharma ji ne 500 de diye")
    assert parsed.intent == "payment"
    assert parsed.customer == "Sharma ji"
    assert parsed.amount == 500
    assert parsed.missing == []
    assert parsed.items == []


def test_balance_today_top_reminder_undo():
    balance = parse_hinglish("Sharma ji ka kitna baaki hai?")
    assert balance.intent == "query_balance"
    assert balance.customer == "Sharma ji"
    assert balance.missing == []

    today = parse_hinglish("Aaj kitna udhaar gaya?")
    assert today.intent == "query_today"
    assert today.customer is None

    top = parse_hinglish("Sabse zyada kiska baaki hai?")
    assert top.intent == "query_top"

    reminder = parse_hinglish("Sharma ji ko yaad dila do")
    assert reminder.intent == "reminder"
    assert reminder.customer == "Sharma ji"
    assert reminder.missing == []

    undo = parse_hinglish("Last wala hata do")
    assert undo.intent == "undo"
    assert undo.missing == []


def test_missing_customer_does_not_guess():
    parsed = parse_hinglish("2 kilo cheeni, 240 rupaye udhaar")
    assert parsed.intent == "credit"
    assert parsed.customer is None
    assert parsed.amount == 240
    assert parsed.missing == ["customer"]
    assert parsed.items[0]["name"] == "Cheeni"


def test_missing_amount_does_not_guess():
    parsed = parse_hinglish("Sharma ji ko cheeni udhaar")
    assert parsed.intent == "credit"
    assert parsed.customer == "Sharma ji"
    assert parsed.amount is None
    assert parsed.missing == ["amount"]
    assert parsed.items[0]["name"] == "Cheeni"


def test_money_without_a_verb_asks_the_type():
    parsed = parse_hinglish("240 rupaye")
    assert parsed.intent == "unknown"
    assert parsed.amount == 240
    assert parsed.missing == ["type"]


def test_word_amounts_and_half_quantity():
    parsed = parse_hinglish("Ramesh ko aadha kilo besan, do sau chaalis rupaye udhaar")
    assert parsed.intent == "credit"
    assert parsed.customer == "Ramesh"
    assert parsed.amount == 240
    assert parsed.items[0]["qty"] == 0.5
    assert parsed.items[0]["unit"] == "kilo"
    assert parsed.items[0]["name"] == "Besan"


def test_rs_prefix_and_payment_word_number():
    parsed = parse_hinglish("Khan bhai ne paanch sau de diye")
    assert parsed.intent == "payment"
    assert parsed.customer == "Khan bhai"
    assert parsed.amount == 500
    assert parsed.missing == []
    prefixed = parse_hinglish("Sohan ko rs 90 udhaar")
    assert prefixed.intent == "credit"
    assert prefixed.customer == "Sohan"
    assert prefixed.amount == 90


def test_amount_without_a_currency_word():
    credit = parse_hinglish("Sharma ji ko 500 udhaar")
    assert credit.intent == "credit"
    assert credit.customer == "Sharma ji"
    assert credit.amount == 500
    assert credit.missing == []
    assert credit.items == []

    same = parse_hinglish("Sharma ji ko 500 rupaye udhaar")
    assert (same.intent, same.customer, same.amount) == (credit.intent, credit.customer, credit.amount)

    payment = parse_hinglish("Gupta ji 300 jama")
    assert payment.intent == "payment"
    assert payment.customer == "Gupta ji"
    assert payment.amount == 300
    assert payment.missing == []

    gave = parse_hinglish("Khan ne 200 diye")
    assert gave.intent == "payment"
    assert gave.customer == "Khan"
    assert gave.amount == 200
    assert gave.missing == []

    goods = parse_hinglish("Ramesh ko 150 ka saman diya")
    assert goods.intent == "credit"
    assert goods.customer == "Ramesh"
    assert goods.amount == 150
    assert goods.missing == []

    spoken = parse_hinglish("Sharma ji ko paanch sau udhaar")
    assert spoken.intent == "credit"
    assert spoken.customer == "Sharma ji"
    assert spoken.amount == 500
    assert spoken.missing == []
    assert spoken.items == []


def test_currency_marks_and_bare_hindi_amount():
    for phrase in ("₹500", "500rs", "500/-", "500 rs"):
        parsed = parse_hinglish(phrase)
        assert parsed.amount == 500, phrase
        assert parsed.intent == "unknown"
        assert parsed.missing == ["type"]

    bare = parse_hinglish("paanch sau")
    assert bare.amount == 500
    assert bare.intent == "unknown"
    assert bare.missing == ["type"]


def test_quantity_phone_and_date_are_not_the_bill():
    qty = parse_hinglish("Sharma ji ko 2 kilo cheeni udhaar")
    assert qty.intent == "credit"
    assert qty.amount is None
    assert qty.missing == ["amount"]
    assert qty.items[0]["name"] == "Cheeni"
    assert qty.items[0]["qty"] == 2.0

    mixed = parse_hinglish("Sharma ji ko 2 kilo cheeni, 500 udhaar")
    assert mixed.amount == 500
    assert mixed.missing == []
    assert mixed.items[0] == {"name": "Cheeni", "qty": 2.0, "unit": "kilo"}

    phone = parse_hinglish("Sharma ji ko 9876543210 udhaar")
    assert phone.amount is None
    assert phone.missing == ["amount"]

    dated = parse_hinglish("15/08/2024 ko 500 udhaar")
    assert dated.intent == "credit"
    assert dated.amount == 500

    assert parse_hinglish("28/11/2026").amount is None
    assert parse_hinglish("2026").amount is None


def test_inr_grouping_and_hindi_speech():
    assert format_inr(240) == "240"
    assert format_inr(1150) == "1,150"
    assert format_inr(3130) == "3,130"
    assert format_inr(100000) == "1,00,000"
    assert hindi_amount(0) == "shunya"
    assert hindi_amount(240) == "do sau chaalis"
    assert hindi_amount(1150) == "ek hazaar ek sau pachaas"
    assert hindi_amount(1500) == "ek hazaar paanch sau"
    assert words_to_number("do sau chaalis") == 240
    assert words_to_number("paanch sau") == 500
    assert words_to_number("cheeni") is None
