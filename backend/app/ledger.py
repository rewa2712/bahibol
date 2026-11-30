"""Customer balances, fuzzy name match, entries, and reminder drafts."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from zoneinfo import ZoneInfo

from app.db import execute, query_all, query_one
from app.parser import HONORIFICS, prettify_name

IST = ZoneInfo("Asia/Kolkata")

BALANCE_SQL = """
COALESCE(SUM(CASE
    WHEN e.type = 'credit' AND e.undone = 0 THEN e.amount
    WHEN e.type = 'payment' AND e.undone = 0 THEN -e.amount
    ELSE 0
END), 0)
"""


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist() -> str:
    return now_ist().date().isoformat()


def now_iso() -> str:
    return now_ist().isoformat(timespec="seconds")


def name_key(name: str) -> str:
    tokens = re.sub(r"[^a-z\s]", "", name.lower()).split()
    kept = [token for token in tokens if token not in HONORIFICS]
    return " ".join(kept)


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_tokens = set(left.split())
    right_tokens = set(right.split())
    if left_tokens and (left_tokens <= right_tokens or right_tokens <= left_tokens):
        return 0.95
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    if len(shorter) >= 4 and longer.startswith(shorter):
        return 0.9
    return SequenceMatcher(None, left, right).ratio()


def resolve_customer(spoken: str) -> dict:
    """Match a spoken name to one khata, or say it is new / ambiguous.

    Ambiguous results are returned instead of picking a guess.
    """
    key = name_key(spoken)
    if not key:
        return {"status": "new", "customer": None, "candidates": []}
    rows = query_all("SELECT id, name, name_key, created_at FROM customers ORDER BY id")
    scored = [( _similarity(key, row["name_key"]), row) for row in rows]
    scored = [pair for pair in scored if pair[0] >= 0.78]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if not scored:
        return {"status": "new", "customer": None, "candidates": []}
    best_score, best = scored[0]
    close = [row for score, row in scored if best_score - score < 0.08]
    if len(close) >= 2:
        return {"status": "ambiguous", "customer": None, "candidates": close[:3]}
    return {"status": "match", "customer": best, "candidates": []}


def create_customer(name: str) -> dict:
    pretty = prettify_name(name)
    created = execute(
        "INSERT INTO customers (name, name_key, created_at) VALUES (?, ?, ?)",
        (pretty, name_key(pretty), now_iso()),
    )
    row = query_one(
        "SELECT id, name, name_key, created_at FROM customers WHERE id = ?",
        (created,),
    )
    if row is None:
        raise RuntimeError("customer insert failed")
    return row


def balance_of(customer_id: int) -> int:
    row = query_one(
        f"SELECT {BALANCE_SQL} AS balance FROM entries e WHERE e.customer_id = ?",
        (customer_id,),
    )
    return int(row["balance"]) if row else 0


def add_entry(
    customer_id: int,
    entry_type: str,
    amount: int,
    items: list[dict] | None = None,
    raw_text: str = "",
    created_at: datetime | None = None,
) -> dict:
    if entry_type not in {"credit", "payment"}:
        raise ValueError("entry type must be credit or payment")
    if amount <= 0:
        raise ValueError("amount must be positive")
    moment = created_at or now_ist()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=IST)
    else:
        moment = moment.astimezone(IST)
    entry_id = execute(
        """
        INSERT INTO entries
            (customer_id, type, amount, items_json, raw_text, created_at, created_on, undone)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0)
        """,
        (
            customer_id,
            entry_type,
            int(amount),
            json.dumps(items or [], ensure_ascii=False),
            raw_text,
            moment.isoformat(timespec="seconds"),
            moment.date().isoformat(),
        ),
    )
    row = query_one("SELECT * FROM entries WHERE id = ?", (entry_id,))
    if row is None:
        raise RuntimeError("entry insert failed")
    return row


def undo_last() -> dict | None:
    row = query_one(
        "SELECT * FROM entries WHERE undone = 0 ORDER BY id DESC LIMIT 1"
    )
    if row is None:
        return None
    execute("UPDATE entries SET undone = 1 WHERE id = ?", (row["id"],))
    row["undone"] = 1
    return row


def today_credit(customer_id: int | None = None) -> int:
    if customer_id is None:
        row = query_one(
            """
            SELECT COALESCE(SUM(amount), 0) AS total
            FROM entries
            WHERE type = 'credit' AND undone = 0 AND created_on = ?
            """,
            (today_ist(),),
        )
    else:
        row = query_one(
            """
            SELECT COALESCE(SUM(amount), 0) AS total
            FROM entries
            WHERE type = 'credit' AND undone = 0 AND created_on = ? AND customer_id = ?
            """,
            (today_ist(), customer_id),
        )
    return int(row["total"]) if row else 0


def total_outstanding() -> int:
    row = query_one(f"SELECT {BALANCE_SQL} AS balance FROM entries e")
    return int(row["balance"]) if row else 0


def list_customers() -> list[dict]:
    rows = query_all(
        f"""
        SELECT c.id, c.name, c.name_key, c.created_at,
               {BALANCE_SQL} AS balance,
               COUNT(e.id) AS entry_count,
               MAX(e.created_at) AS last_at
        FROM customers c
        LEFT JOIN entries e ON e.customer_id = c.id
        GROUP BY c.id
        ORDER BY balance DESC, c.name COLLATE NOCASE
        """
    )
    for row in rows:
        row["balance"] = int(row["balance"])
        row["entry_count"] = int(row["entry_count"])
    return rows


def top_debtor() -> dict | None:
    rows = [row for row in list_customers() if row["balance"] > 0]
    return rows[0] if rows else None


def get_customer(customer_id: int) -> dict | None:
    row = query_one(
        "SELECT id, name, name_key, created_at FROM customers WHERE id = ?",
        (customer_id,),
    )
    if row is None:
        return None
    row["balance"] = balance_of(customer_id)
    return row


def list_entries(customer_id: int) -> list[dict]:
    rows = query_all(
        """
        SELECT id, customer_id, type, amount, items_json, raw_text, created_at, created_on, undone
        FROM entries
        WHERE customer_id = ?
        ORDER BY id DESC
        """,
        (customer_id,),
    )
    for row in rows:
        row["items"] = json.loads(row.pop("items_json") or "[]")
        row["undone"] = bool(row["undone"])
    return rows


def create_reminder(customer_id: int, message: str) -> dict:
    reminder_id = execute(
        """
        INSERT INTO reminders (customer_id, message, status, created_at)
        VALUES (?, ?, 'draft', ?)
        """,
        (customer_id, message, now_iso()),
    )
    return get_reminder(reminder_id)


def get_reminder(reminder_id: int) -> dict | None:
    row = query_one(
        """
        SELECT r.id, r.customer_id, r.message, r.status, r.created_at, c.name AS customer_name
        FROM reminders r
        JOIN customers c ON c.id = r.customer_id
        WHERE r.id = ?
        """,
        (reminder_id,),
    )
    return row


def set_reminder_status(reminder_id: int, status: str) -> dict | None:
    if status not in {"draft", "sent", "cancelled"}:
        raise ValueError("bad reminder status")
    current = get_reminder(reminder_id)
    if current is None:
        return None
    if current["status"] != "draft":
        return current
    execute("UPDATE reminders SET status = ? WHERE id = ?", (status, reminder_id))
    return get_reminder(reminder_id)


def shift_days(days: int, hour: int = 11) -> datetime:
    moment = now_ist().replace(hour=hour, minute=15, second=0, microsecond=0)
    return moment - timedelta(days=days)
