"""Turn orchestration: parse, ask one follow-up, or write the khata."""

from __future__ import annotations

import json
import re

from app.db import clear_state, execute, get_state, query_all, query_one, set_state
from app.ledger import (
    add_entry,
    balance_of,
    create_customer,
    create_reminder,
    get_customer,
    get_reminder,
    now_iso,
    resolve_customer,
    set_reminder_status,
    today_credit,
    top_debtor,
    total_outstanding,
    undo_last,
)
from app.numbers import MAX_RUPEES, words_to_number
from app.parser import (
    INTENT_CREDIT,
    INTENT_PAYMENT,
    Parsed,
    is_cancel_phrase,
    looks_like_name,
    missing_fields,
    normalize,
    parse_hinglish,
    prettify_name,
)
from app.replies import (
    balance_reply,
    credit_reply,
    payment_reply,
    question_for,
    reminder_body,
    reminder_reply,
    today_reply,
    top_reply,
    total_reply,
    understood_line,
    undo_reply,
)

PENDING_KEY = "pending"


def load_pending() -> dict | None:
    raw = get_state(PENDING_KEY)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def save_pending(parsed: Parsed) -> None:
    set_state(PENDING_KEY, json.dumps(parsed.to_dict(), ensure_ascii=False))


def clear_pending() -> None:
    clear_state(PENDING_KEY)


def _parsed_from_state(data: dict) -> Parsed:
    return Parsed(
        intent=data.get("intent") or "unknown",
        customer=data.get("customer"),
        amount=data.get("amount"),
        items=list(data.get("items") or []),
        missing=list(data.get("missing") or []),
        choices=list(data.get("choices") or []),
        raw=data.get("raw") or "",
    )


def merge_followup(pending: dict, text: str, parsed: Parsed) -> Parsed:
    """Fill the one field we asked for. A brand-new complete command wins."""
    if parsed.intent in {"undo", "query_today", "query_top", "query_total"}:
        return parsed
    if parsed.intent in {"credit", "payment", "reminder", "query_balance"} and not parsed.missing:
        return parsed

    base = _parsed_from_state(pending)
    normal = normalize(text)

    if "type" in base.missing:
        if INTENT_PAYMENT.search(normal) or normal in {"jama", "payment", "vasool"}:
            base.intent = "payment"
        elif INTENT_CREDIT.search(normal) or normal in {"udhaar", "udhar", "credit"}:
            base.intent = "credit"
        elif parsed.intent in {"credit", "payment"}:
            base.intent = parsed.intent
        if base.intent in {"credit", "payment"}:
            base.missing = [item for item in base.missing if item != "type"]

    if "choice" in base.missing and base.choices:
        picked = _match_choice(text, base.choices)
        if picked:
            base.customer = picked
            base.missing = [item for item in base.missing if item != "choice"]

    if "customer" in base.missing:
        incoming = parsed.customer
        if incoming:
            base.customer = incoming
        elif looks_like_name(text):
            base.customer = prettify_name(normalize(text))
        if base.customer:
            base.missing = [item for item in base.missing if item != "customer"]

    if "amount" in base.missing:
        amount = parsed.amount if parsed.amount is not None else _amount_from_short_reply(text)
        if amount is not None:
            base.amount = amount
            base.missing = [item for item in base.missing if item != "amount"]

    if parsed.items and not base.items:
        base.items = parsed.items

    # Recompute required fields after the answer, without dropping a type question
    # that is still unanswered.
    still_type = "type" in base.missing
    base.missing = missing_fields(base.intent, base.customer, base.amount)
    if still_type and base.intent not in {"credit", "payment"}:
        base.missing = ["type"] + [item for item in base.missing if item != "type"]
    return base


def _amount_from_short_reply(text: str) -> int | None:
    """A follow-up that is only a number: '240' or 'do sau chaalis'."""
    normal = normalize(text)
    if re.fullmatch(r"\d{1,7}", normal):
        value = int(normal)
        if 0 < value <= MAX_RUPEES:
            return value
    return words_to_number(normal)


def _match_choice(text: str, choices: list[str]) -> str | None:
    spoken = normalize(text)
    for choice in choices:
        if normalize(choice) == spoken or name_contained(spoken, choice):
            return choice
    resolved = resolve_customer(text)
    if resolved["status"] == "match":
        name = resolved["customer"]["name"]
        if name in choices:
            return name
    return None


def name_contained(spoken: str, choice: str) -> bool:
    from app.ledger import name_key

    left = name_key(spoken)
    right = name_key(choice)
    return bool(left) and left == right


def handle_text(text: str) -> dict:
    clean = (text or "").strip()
    if not clean:
        return _finish(clean, "Kuch boliye ya likhiye.", "Kuch boliye ya likhiye.", "clarify", None, None)
    parsed = parse_hinglish(clean)
    return handle_parsed(clean, parsed)


def handle_parsed(user_text: str, parsed: Parsed) -> dict:
    pending = load_pending()
    if pending and is_cancel_phrase(user_text):
        clear_pending()
        return _finish(user_text, "Theek hai, woh baat rakh di.", "Theek hai, woh baat rakh di.", "clarify", None, parsed)

    if pending:
        parsed = merge_followup(pending, user_text, parsed)

    if parsed.intent == "unknown" and not parsed.missing:
        clear_pending()
        shown, spoken = question_for(parsed)
        return _finish(user_text, shown, spoken, "clarify", None, parsed)

    if parsed.missing:
        # Choice / field questions must remember what we already understood.
        save_pending(parsed)
        shown, spoken = question_for(parsed)
        return _finish(user_text, shown, spoken, "clarify", None, parsed)

    clear_pending()
    return _execute(user_text, parsed)


def _execute(user_text: str, parsed: Parsed) -> dict:
    intent = parsed.intent
    if intent == "undo":
        return _do_undo(user_text, parsed)
    if intent == "query_today":
        return _do_today(user_text, parsed)
    if intent == "query_top":
        return _do_top(user_text, parsed)
    if intent == "query_total":
        shown, spoken = total_reply(total_outstanding())
        return _finish(user_text, shown, spoken, "total", None, parsed)
    if intent in {"credit", "payment", "query_balance", "reminder"}:
        return _do_customer_intent(user_text, parsed)
    shown, spoken = question_for(Parsed(intent="unknown"))
    return _finish(user_text, shown, spoken, "clarify", None, parsed)


def _do_undo(user_text: str, parsed: Parsed) -> dict:
    entry = undo_last()
    if entry is None:
        return _finish(
            user_text,
            "Hatane layak koi entry nahi hai.",
            "Hatane layak koi entry nahi hai.",
            "undo",
            None,
            parsed,
        )
    customer = get_customer(entry["customer_id"])
    name = customer["name"] if customer else "khata"
    balance = balance_of(entry["customer_id"])
    shown, spoken = undo_reply(name, balance)
    return _finish(user_text, shown, spoken, "undo", None, parsed)


def _do_today(user_text: str, parsed: Parsed) -> dict:
    customer_id = None
    name = None
    if parsed.customer:
        resolved = resolve_customer(parsed.customer)
        if resolved["status"] == "match":
            customer_id = resolved["customer"]["id"]
            name = resolved["customer"]["name"]
        elif resolved["status"] == "ambiguous":
            return _ask_choice(user_text, parsed, resolved["candidates"])
        else:
            return _finish(
                user_text,
                f"{parsed.customer} ka khata nahi mila.",
                f"{parsed.customer} ka khata nahi mila.",
                "clarify",
                None,
                parsed,
            )
    shown, spoken = today_reply(today_credit(customer_id), name)
    return _finish(user_text, shown, spoken, "today", None, parsed)


def _do_top(user_text: str, parsed: Parsed) -> dict:
    top = top_debtor()
    if top is None:
        shown, spoken = top_reply(None, 0)
    else:
        shown, spoken = top_reply(top["name"], top["balance"])
    return _finish(user_text, shown, spoken, "top", None, parsed)


def _do_customer_intent(user_text: str, parsed: Parsed) -> dict:
    resolved = resolve_customer(parsed.customer or "")
    if resolved["status"] == "ambiguous":
        return _ask_choice(user_text, parsed, resolved["candidates"])

    created = False
    if resolved["status"] == "new":
        if parsed.intent in {"query_balance", "reminder"}:
            return _finish(
                user_text,
                f"{parsed.customer} ka khata nahi mila.",
                f"{parsed.customer} ka khata nahi mila.",
                "clarify",
                None,
                parsed,
            )
        customer = create_customer(parsed.customer or "")
        created = True
    else:
        customer = resolved["customer"]

    # Speak and store the canonical khata name, not a partial nickname.
    parsed.customer = customer["name"]
    balance = balance_of(customer["id"])

    if parsed.intent == "query_balance":
        shown, spoken = balance_reply(customer["name"], balance)
        return _finish(user_text, shown, spoken, "balance", None, parsed)

    if parsed.intent == "reminder":
        if balance <= 0:
            return _finish(
                user_text,
                f"{customer['name']} ka koi baaki nahi hai, yaad dilane ki zarurat nahi.",
                f"{customer['name']} ka koi baaki nahi hai.",
                "reminder",
                None,
                parsed,
            )
        body = reminder_body(customer["name"], balance)
        reminder = create_reminder(customer["id"], body)
        shown, spoken = reminder_reply(customer["name"], balance)
        return _finish(user_text, shown, spoken, "reminder", reminder, parsed)

    if parsed.intent == "credit":
        add_entry(customer["id"], "credit", int(parsed.amount), parsed.items, user_text)
        balance = balance_of(customer["id"])
        shown, spoken = credit_reply(customer["name"], int(parsed.amount), balance, created)
        return _finish(user_text, shown, spoken, "credit", None, parsed)

    add_entry(customer["id"], "payment", int(parsed.amount), parsed.items, user_text)
    balance = balance_of(customer["id"])
    shown, spoken = payment_reply(customer["name"], int(parsed.amount), balance, created)
    return _finish(user_text, shown, spoken, "payment", None, parsed)


def _ask_choice(user_text: str, parsed: Parsed, candidates: list[dict]) -> dict:
    parsed.choices = [row["name"] for row in candidates]
    parsed.missing = ["choice"]
    save_pending(parsed)
    shown, spoken = question_for(parsed)
    return _finish(user_text, shown, spoken, "clarify", None, parsed)


def _finish(
    user_text: str,
    shown: str,
    spoken: str,
    kind: str,
    reminder: dict | None,
    parsed: Parsed | None,
) -> dict:
    reminder_payload = None
    if reminder is not None:
        reminder_payload = {
            "reminder_id": reminder["id"],
            "status": reminder["status"],
            "message": reminder["message"],
            "customer_name": reminder["customer_name"],
        }
    understood = understood_line(parsed) if parsed else None
    message_payload = dict(reminder_payload or {})
    if understood:
        message_payload["understood"] = understood
    if not message_payload:
        message_payload = None
    if user_text:
        _insert_message("user", user_text, None, "user", None)
    assistant = _insert_message("assistant", shown, spoken, kind, message_payload)
    assistant["understood"] = understood
    return {
        "user_message": {"role": "user", "text": user_text},
        "assistant_message": assistant,
        "reminder": reminder_payload,
        "parsed": parsed.to_dict() if parsed else None,
        "understood": understood,
    }


def _insert_message(role: str, text: str, speak_text: str | None, kind: str, payload: dict | None) -> dict:
    message_id = execute(
        """
        INSERT INTO messages (role, text, speak_text, kind, payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            role,
            text,
            speak_text,
            kind,
            json.dumps(payload, ensure_ascii=False) if payload else None,
            now_iso(),
        ),
    )
    row = query_one("SELECT * FROM messages WHERE id = ?", (message_id,))
    if row is None:
        raise RuntimeError("message insert failed")
    if row.get("payload"):
        row["payload"] = json.loads(row["payload"])
    else:
        row["payload"] = None
    return row


def list_messages() -> list[dict]:
    rows = query_all(
        "SELECT id, role, text, speak_text, kind, payload, created_at FROM messages ORDER BY id"
    )
    for row in rows:
        payload = json.loads(row["payload"]) if row.get("payload") else None
        if payload and payload.get("reminder_id"):
            reminder = get_reminder(int(payload["reminder_id"]))
            if reminder:
                payload["status"] = reminder["status"]
                payload["message"] = reminder["message"]
                payload["customer_name"] = reminder["customer_name"]
        row["payload"] = payload
    return rows


def approve_reminder(reminder_id: int, send: bool) -> dict:
    current = get_reminder(reminder_id)
    if current is None:
        return {"ok": False, "error": "Yaad nahi mili."}
    if current["status"] != "draft":
        return {"ok": True, "reminder": current, "assistant_message": None}
    updated = set_reminder_status(reminder_id, "sent" if send else "cancelled")
    if updated is None:
        return {"ok": False, "error": "Yaad nahi mili."}
    if send and updated["status"] == "sent":
        text = f"Yaad bhej di. {updated['customer_name']} wala message sent mark ho gaya."
        speak = f"{updated['customer_name']} ko yaad bhej di."
        kind = "reminder_sent"
    elif not send and updated["status"] == "cancelled":
        text = "Yaad nahi bheji."
        speak = "Yaad nahi bheji."
        kind = "reminder_cancelled"
    else:
        # Already decided earlier. Don't add another chat line.
        return {"ok": True, "reminder": updated, "assistant_message": None}
    # The draft bubble already carries the card. This line is only the decision.
    assistant = _insert_message("assistant", text, speak, kind, None)
    return {"ok": True, "reminder": updated, "assistant_message": assistant}


def reset_book() -> None:
    from app.db import connect
    from app.seed import seed_demo

    with connect() as conn:
        conn.executescript(
            """
            DELETE FROM messages;
            DELETE FROM reminders;
            DELETE FROM entries;
            DELETE FROM customers;
            DELETE FROM app_state;
            """
        )
    seed_demo()
