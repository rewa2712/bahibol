"""Five sample khatas so demo mode is useful before the first utterance."""

from __future__ import annotations

from app.db import execute, query_one
from app.ledger import add_entry, create_customer, now_iso, shift_days

WELCOME = (
    "Namaste. Main BahiBol hoon. Mic daba kar boliye, ya neeche likh kar bhejein. "
    "Jaise: Sharma ji ko 240 rupaye udhaar."
)


def seed_if_empty() -> bool:
    existing = query_one("SELECT COUNT(*) AS n FROM customers")
    if existing and int(existing["n"]) > 0:
        return False
    seed_demo()
    return True


def seed_demo() -> None:
    """Insert the demo kirana book. Caller must start from an empty customer table."""
    sharma = create_customer("Sharma ji")
    gupta = create_customer("Gupta ji")
    verma = create_customer("Verma ji")
    khan = create_customer("Khan bhai")
    ramesh = create_customer("Ramesh")

    add_entry(
        sharma["id"],
        "credit",
        700,
        [{"name": "Aata", "qty": 10, "unit": "kilo"}],
        "seed",
        created_at=shift_days(3),
    )
    add_entry(
        sharma["id"],
        "credit",
        410,
        [{"name": "Fortune Tel", "qty": 2, "unit": "litre"}],
        "seed",
        created_at=shift_days(1, hour=18),
    )
    add_entry(
        sharma["id"],
        "payment",
        200,
        [],
        "seed",
        created_at=shift_days(1, hour=19),
    )
    # 700 + 410 - 200 = 910. The sample credit of 240 then lands on 1,150.

    add_entry(
        gupta["id"],
        "credit",
        1500,
        [{"name": "Aata", "qty": 1, "unit": "bori"}],
        "seed",
        created_at=shift_days(5),
    )
    add_entry(
        verma["id"],
        "credit",
        400,
        [{"name": "Chai Patti", "qty": 1, "unit": "kilo"}],
        "seed",
        created_at=shift_days(4),
    )
    add_entry(
        verma["id"],
        "payment",
        400,
        [],
        "seed",
        created_at=shift_days(1, hour=10),
    )
    add_entry(
        khan["id"],
        "credit",
        600,
        [{"name": "Cheeni", "qty": 5, "unit": "kilo"}],
        "seed",
        created_at=shift_days(2),
    )
    add_entry(
        khan["id"],
        "payment",
        100,
        [],
        "seed",
        created_at=shift_days(2, hour=17),
    )
    add_entry(
        ramesh["id"],
        "credit",
        220,
        [{"name": "Doodh", "qty": 4, "unit": "litre"}],
        "seed",
        created_at=shift_days(0, hour=8),
    )

    execute(
        """
        INSERT INTO messages (role, text, speak_text, kind, payload, created_at)
        VALUES ('assistant', ?, ?, 'info', NULL, ?)
        """,
        (WELCOME, "Namaste. Main BahiBol hoon. Mic daba kar boliye, ya neeche likh kar bhejein.", now_iso()),
    )
