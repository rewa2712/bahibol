"""Short Hindi replies. Screen text keeps Indian digits; speech uses words."""

from __future__ import annotations

from app.numbers import format_inr, hindi_amount
from app.parser import Parsed


def _pair(shown: str, spoken: str | None = None) -> tuple[str, str]:
    return shown, spoken or shown


def question_for(parsed: Parsed) -> tuple[str, str]:
    missing = parsed.missing[0] if parsed.missing else ""
    if missing == "choice":
        options = " ya ".join(parsed.choices) or "inme se kaun"
        return _pair(f"Kaun sa khata: {options}?")
    if missing == "type":
        return _pair("Yeh udhaar hai ya jama?")
    if missing == "customer":
        prompts = {
            "payment": "Kisne paise diye?",
            "reminder": "Kis ko yaad dilana hai?",
            "query_balance": "Kis ka baaki bataun?",
            "credit": "Kis customer ke naam pe likhun?",
        }
        return _pair(prompts.get(parsed.intent, "Kis customer ke naam pe?"))
    if missing == "amount":
        if parsed.intent == "payment":
            return _pair("Kitne rupaye mile?")
        return _pair("Kitne rupaye ka udhaar hai?")
    return _pair("Samajh nahi aaya. Udhaar, jama, baaki, ya yaad — seedha boliye.")


def credit_reply(name: str, amount: int, balance: int, created: bool) -> tuple[str, str]:
    shown = f"{name} ke khate mein {format_inr(amount)} jod diye, ab total {format_inr(balance)}"
    spoken = (
        f"{name} ke khate mein {hindi_amount(amount)} jod diye, ab total {hindi_amount(balance)}"
    )
    if created:
        shown = f"Naya khata {name}. " + shown
        spoken = f"Naya khata {name}. " + spoken
    return shown, spoken


def payment_reply(name: str, amount: int, balance: int, created: bool) -> tuple[str, str]:
    if balance < 0:
        advance = abs(balance)
        shown = f"{name} se {format_inr(amount)} jama kar diye, ab {format_inr(advance)} rupaye advance hai"
        spoken = (
            f"{name} se {hindi_amount(amount)} jama kar diye, ab {hindi_amount(advance)} rupaye advance hai"
        )
    elif balance == 0:
        shown = f"{name} se {format_inr(amount)} jama kar diye, ab koi baaki nahi"
        spoken = f"{name} se {hindi_amount(amount)} jama kar diye, ab koi baaki nahi"
    else:
        shown = f"{name} se {format_inr(amount)} jama kar diye, ab baaki {format_inr(balance)}"
        spoken = f"{name} se {hindi_amount(amount)} jama kar diye, ab baaki {hindi_amount(balance)}"
    if created:
        shown = f"Naya khata {name}. " + shown
        spoken = f"Naya khata {name}. " + spoken
    return shown, spoken


def balance_reply(name: str, balance: int) -> tuple[str, str]:
    if balance < 0:
        advance = abs(balance)
        return _pair(
            f"{name} ke khate mein {format_inr(advance)} rupaye advance hai",
            f"{name} ke khate mein {hindi_amount(advance)} rupaye advance hai",
        )
    if balance == 0:
        return _pair(f"{name} ka koi baaki nahi hai")
    return _pair(
        f"{name} ka baaki {format_inr(balance)} rupaye hai",
        f"{name} ka baaki {hindi_amount(balance)} rupaye hai",
    )


def today_reply(total: int, name: str | None = None) -> tuple[str, str]:
    if name:
        shown = f"Aaj {name} ka {format_inr(total)} rupaye udhaar gaya"
        spoken = f"Aaj {name} ka {hindi_amount(total)} rupaye udhaar gaya"
    else:
        shown = f"Aaj {format_inr(total)} rupaye udhaar gaya"
        spoken = f"Aaj {hindi_amount(total)} rupaye udhaar gaya"
    return shown, spoken


def top_reply(name: str | None, balance: int) -> tuple[str, str]:
    if not name or balance <= 0:
        return _pair("Kisi ka baaki nahi hai")
    return _pair(
        f"Sabse zyada baaki {name} ka hai, {format_inr(balance)} rupaye",
        f"Sabse zyada baaki {name} ka hai, {hindi_amount(balance)} rupaye",
    )


def total_reply(total: int) -> tuple[str, str]:
    if total < 0:
        return _pair(
            f"Kul {format_inr(abs(total))} rupaye advance pada hai",
            f"Kul {hindi_amount(abs(total))} rupaye advance pada hai",
        )
    return _pair(
        f"Kul baaki {format_inr(total)} rupaye hai",
        f"Kul baaki {hindi_amount(total)} rupaye hai",
    )


def undo_reply(name: str, balance: int) -> tuple[str, str]:
    if balance < 0:
        shown = f"Aakhri entry hata di. {name} ke khate mein ab {format_inr(abs(balance))} advance hai"
        spoken = f"Aakhri entry hata di. {name} ke khate mein ab {hindi_amount(abs(balance))} advance hai"
        return shown, spoken
    return _pair(
        f"Aakhri entry hata di. {name} ka baaki ab {format_inr(balance)}",
        f"Aakhri entry hata di. {name} ka baaki ab {hindi_amount(balance)}",
    )


def reminder_reply(name: str, balance: int) -> tuple[str, str]:
    shown = f"{name} ko yaad dilane ka message taiyar hai. Bhejein?"
    spoken = f"{name} ke {hindi_amount(balance)} rupaye baaki hain. Yaad dilane ka message taiyar hai. Bhejein?"
    return shown, spoken


def reminder_body(name: str, balance: int) -> str:
    return (
        f"Namaste {name}, aapke khate mein {format_inr(balance)} rupaye baaki hain. "
        f"Kripya jald jama kar dijiye. Dhanyavaad."
    )


def understood_line(parsed: Parsed) -> str | None:
    if parsed.intent not in {"credit", "payment"} or parsed.amount is None or not parsed.customer:
        return None
    kind = "Udhaar" if parsed.intent == "credit" else "Jama"
    goods = ""
    if parsed.items:
        bits = []
        for item in parsed.items:
            qty = item["qty"]
            qty_text = str(int(qty)) if float(qty).is_integer() else str(qty)
            unit = f" {item['unit']}" if item.get("unit") else ""
            bits.append(f"{qty_text}{unit} {item['name']}")
        goods = " · " + ", ".join(bits)
    return f"Samjha: {kind} · {parsed.customer} · ₹{format_inr(parsed.amount)}{goods}"
