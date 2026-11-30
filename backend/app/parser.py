"""Rule-based Hinglish parser used when Gemini is not configured.

The parser never invents a customer or an amount. If either is required and
missing, the result lists it under ``missing`` so the dialog can ask one
short follow-up question.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.numbers import MAX_RUPEES, MULTIPLIERS, WORD_TO_INT, parse_qty, words_to_number

_NUMBER_WORDS = "|".join(
    sorted(set(WORD_TO_INT) | set(MULTIPLIERS), key=len, reverse=True)
)

HONORIFICS = ("ji", "bhai", "bhaiya", "ben", "behen", "sahab", "sahib")
PARTICLES = ("ko", "ne", "se", "ka", "ki")
UNITS = {
    "kilo": "kilo",
    "kg": "kilo",
    "gram": "gram",
    "grams": "gram",
    "g": "gram",
    "liter": "litre",
    "litre": "litre",
    "ltr": "litre",
    "packet": "packet",
    "pack": "packet",
    "darjan": "darjan",
    "bottle": "bottle",
    "botal": "bottle",
    "pouch": "pouch",
    "pau": "pau",
    "pao": "pau",
    "bora": "bora",
    "bori": "bori",
}

# Tokens that must never become a customer name on their own.
BAN_NAME = {
    "aaj",
    "kal",
    "abhi",
    "kitna",
    "kitne",
    "kiska",
    "kiski",
    "kis",
    "kaun",
    "kya",
    "kyun",
    "sabse",
    "zyada",
    "jyada",
    "adhik",
    "last",
    "wala",
    "wali",
    "udhaar",
    "udhar",
    "baaki",
    "bakaya",
    "hisaab",
    "hisab",
    "khata",
    "yaad",
    "rupaye",
    "rupay",
    "rupee",
    "rupees",
    "rs",
    "kul",
    "total",
    "sab",
    "sabka",
    "naam",
    "customer",
    "undo",
    "hata",
    "mita",
    "please",
    "plz",
    "bhejo",
    "bhejein",
    "likh",
    "jod",
    "de",
    "diye",
    "diya",
    "jama",
    "payment",
    "credit",
    "amount",
    "paise",
    "paisa",
    "mein",
    "me",
    "par",
    "pe",
    "hai",
    "hain",
    "tha",
    "thi",
    "gaya",
    "gaye",
    "hua",
    "hue",
    "kar",
    "karo",
    "do",
    "ek",
    "aur",
    "and",
    "theek",
    "nahi",
    "nahin",
    "haan",
    "han",
    "bas",
    "sirf",
    "ko",
    "ne",
    "se",
    "ka",
    "ki",
    "ke",
    "wale",
    "wali",
} | set(UNITS)

INTENT_UNDO = re.compile(
    r"\b(undo|hata\s+do|hata\s+dijiye|hata\s+dena|mita\s+do|mitao|galat\s+entry)\b"
    r"|last\s+wala\s+hata"
)
INTENT_REMINDER = re.compile(r"yaad\s+dila|yaad\s+dilao|yaad\s+dilana|reminder\s+bhej")
INTENT_TOP = re.compile(r"sabse\s+(zyada|jyada|adhik|bada)|sabse\s+bada\s+baaki")
INTENT_TODAY = re.compile(r"\baaj\b")
INTENT_TOTAL = re.compile(r"kul\s+baaki|total\s+baaki|sabka\s+baaki|kul\s+kitna|poora\s+baaki")
INTENT_BALANCE = re.compile(
    r"kitna\s+baaki|baaki\s+kitna|kitna\s+bacha|kitna\s+dena|kitna\s+lena|"
    r"hisaab\s+batao|khata\s+batao|baaki\s+hai|baaki\s+batao|kitna\s+udhaar\s+hai|"
    r"kitna\s+baaki\s+hai"
)
INTENT_PAYMENT = re.compile(
    r"de\s+diye|de\s+diya|de\s+diye\s+hain|jama|vasool|payment|chuka\s+diye|"
    r"chuka\s+diya|wapas|wapis|pay\s+kar|mil\s+gaye|aa\s+gaye"
)
INTENT_CREDIT = re.compile(r"udhaar|udhar|khate\s+me|khate\s+mein|likh\s+do|jod\s+do|\bcredit\b")

HONORIFIC_RE = re.compile(
    r"\b([a-z][a-z']+(?:\s+[a-z][a-z']+){0,2})\s+(" + "|".join(HONORIFICS) + r")\b"
)
PARTICLE_RE = re.compile(
    r"\b([a-z][a-z']+(?:\s+[a-z][a-z']+){0,2})\s+(" + "|".join(PARTICLES) + r")\b"
)
DIGIT_AMOUNT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:rupaye|rupay|rupees|rupee|rs\.?|inr|/-)\b"
)
DIGIT_RS_FIRST_RE = re.compile(
    r"\b(?:rs\.?|inr|rupaye|rupay)\s*(\d+(?:\.\d+)?)\b"
)
DIGIT_PAYMENT_AMOUNT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:de\s+diye|de\s+diya|jama|vasool|payment|chuka)\b"
)
WORD_AMOUNT_RE = re.compile(
    rf"\b((?:(?:{_NUMBER_WORDS})\s+){{0,5}}(?:{_NUMBER_WORDS}))\s*(?:rupaye|rupay|rupees|rupee|rs\.?)\b"
)
WORD_PAYMENT_RE = re.compile(
    rf"\b((?:(?:{_NUMBER_WORDS})\s+){{0,5}}(?:{_NUMBER_WORDS}))\s*(?:de\s+diye|de\s+diya|jama|vasool|chuka)\b"
)
# "500 udhaar" / "paanch sau diye" with no "rupaye". The cue stays in the
# sentence so intent detection still sees udhaar, jama, or diye.
_LEDGER_CUE = r"udhaar|udhar|jama|diye|diya|de|ka"
DIGIT_CUE_RE = re.compile(rf"\b(\d{{1,7}}(?:\.\d+)?)\s+(?:{_LEDGER_CUE})\b")
WORD_CUE_RE = re.compile(
    rf"\b((?:(?:{_NUMBER_WORDS})\s+){{0,5}}(?:{_NUMBER_WORDS}))\s+(?:{_LEDGER_CUE})\b"
)
_BARE_WORD_AMOUNT_RE = re.compile(
    rf"^(?:(?:{_NUMBER_WORDS})\s+){{0,5}}(?:{_NUMBER_WORDS})$"
)

QTY_TOKEN = (
    r"(?:\d+(?:\.\d+)?|ek|do|teen|tin|char|chaar|paanch|panch|che|chhe|chhah|"
    r"saat|aath|ath|nau|das|aadha|adha|half|dedh|dhai)"
)
UNIT_TOKEN = (
    r"kilo|kg|gram|grams|g|liter|litre|ltr|packet|pack|darjan|bottle|botal|"
    r"pouch|pau|pao|bora|bori"
)
ITEM_RE = re.compile(
    rf"^(?P<qty>{QTY_TOKEN})(?:\s+(?P<unit>{UNIT_TOKEN}))?\s+(?P<name>[a-z][a-z0-9]*(?:\s+[a-z][a-z0-9]*){{0,3}})$"
)

SAMPLES: list[dict[str, str]] = [
    {
        "id": "credit",
        "label": "Udhaar likho",
        "text": "Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar",
    },
    {
        "id": "payment",
        "label": "Jama",
        "text": "Sharma ji ne 500 de diye",
    },
    {
        "id": "balance",
        "label": "Baaki",
        "text": "Sharma ji ka kitna baaki hai?",
    },
    {
        "id": "today",
        "label": "Aaj ka udhaar",
        "text": "Aaj kitna udhaar gaya?",
    },
    {
        "id": "top",
        "label": "Sabse zyada",
        "text": "Sabse zyada kiska baaki hai?",
    },
    {
        "id": "remind",
        "label": "Yaad dilao",
        "text": "Sharma ji ko yaad dila do",
    },
    {
        "id": "undo",
        "label": "Undo",
        "text": "Last wala hata do",
    },
    {
        "id": "followup",
        "label": "Adhoora sawal",
        "text": "240 rupaye udhaar",
    },
]


@dataclass
class Parsed:
    intent: str
    customer: str | None = None
    amount: int | None = None
    items: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    choices: list[str] = field(default_factory=list)
    raw: str = ""

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "customer": self.customer,
            "amount": self.amount,
            "items": self.items,
            "missing": list(self.missing),
            "choices": list(self.choices),
            "raw": self.raw,
        }


def normalize(text: str) -> str:
    lowered = text.lower().replace("₹", " rs ")
    # "500/-" is the usual kirana way to write rupees. Keep it as a currency mark
    # before the punctuation strip turns the slash into a space.
    lowered = lowered.replace("/-", " rs ")
    lowered = lowered.replace("।", " ").replace("?", " ").replace("!", " ")
    lowered = lowered.replace(",", " , ")
    lowered = re.sub(r"[^a-z0-9\s,.'']", " ", lowered)
    lowered = lowered.replace("'", "")
    return re.sub(r"\s+", " ", lowered).strip()


def prettify_name(name: str) -> str:
    parts: list[str] = []
    for word in name.split():
        if word.lower() in HONORIFICS:
            parts.append(word.lower())
        else:
            parts.append(word[:1].upper() + word[1:].lower())
    return " ".join(parts).strip()


def prettify_item(name: str) -> str:
    return " ".join(word[:1].upper() + word[1:].lower() for word in name.split() if word)


def _bad_name(name: str) -> bool:
    tokens = name.split()
    if not tokens:
        return True
    if all(token in BAN_NAME or token in HONORIFICS for token in tokens):
        return True
    if tokens[0] in BAN_NAME:
        return True
    return False


def extract_customer(text: str) -> str | None:
    for match in HONORIFIC_RE.finditer(text):
        name = f"{match.group(1)} {match.group(2)}"
        if not _bad_name(match.group(1)):
            return prettify_name(name)
    for match in PARTICLE_RE.finditer(text):
        name = match.group(1)
        if not _bad_name(name):
            return prettify_name(name)
    return None


def _clean_amount(value: float) -> int | None:
    amount = int(round(value))
    if amount <= 0 or amount > MAX_RUPEES:
        return None
    return amount


def extract_amount(text: str) -> tuple[int | None, str]:
    """Return (amount, text_with_the_amount_phrase_removed)."""
    for pattern in (DIGIT_AMOUNT_RE, DIGIT_RS_FIRST_RE):
        match = pattern.search(text)
        if not match:
            continue
        amount = _clean_amount(float(match.group(1)))
        if amount is not None:
            return amount, _blank(text, match.start(), match.end())
    match = DIGIT_PAYMENT_AMOUNT_RE.search(text)
    if match:
        amount = _clean_amount(float(match.group(1)))
        if amount is not None:
            # Keep the payment verb so intent detection still sees it.
            return amount, _blank(text, match.start(1), match.end(1))
    for pattern, keep_tail in ((WORD_AMOUNT_RE, False), (WORD_PAYMENT_RE, True)):
        for match in pattern.finditer(text):
            amount = words_to_number(match.group(1))
            if amount is None:
                continue
            if keep_tail:
                return amount, _blank(text, match.start(1), match.end(1))
            return amount, _blank(text, match.start(), match.end())
    # No currency word: "500 udhaar", "200 diye", "150 ka saman", "paanch sau udhaar".
    # A quantity ("2 kilo", "ek packet") does not match because the next word is a unit.
    match = DIGIT_CUE_RE.search(text)
    if match:
        amount = _clean_amount(float(match.group(1)))
        if amount is not None:
            return amount, _blank(text, match.start(1), match.end(1))
    for match in WORD_CUE_RE.finditer(text):
        amount = words_to_number(match.group(1))
        if amount is None:
            continue
        return amount, _blank(text, match.start(1), match.end(1))
    bare = _bare_amount(text)
    if bare is not None:
        return bare, ""
    return None, text


def _bare_amount(text: str) -> int | None:
    """A whole utterance that is only a sum: '500', 'paanch sau', '500 rs'.

    A bare four-digit year is left alone. '500/-' and '₹500' are already
    rewritten to an 'rs' phrase by normalize(), so they hit the currency
    patterns above.
    """
    compact = text.strip(" ,")
    if re.fullmatch(r"\d{1,7}(?:\.\d+)?", compact):
        if re.fullmatch(r"(19|20)\d{2}", compact):
            return None
        return _clean_amount(float(compact))
    if _BARE_WORD_AMOUNT_RE.fullmatch(compact):
        return words_to_number(compact)
    return None


def _blank(text: str, start: int, end: int) -> str:
    return re.sub(r"\s+", " ", (text[:start] + " " + text[end:]).strip())


def detect_intent(text: str, customer: str | None, amount: int | None) -> str:
    if INTENT_UNDO.search(text):
        return "undo"
    if INTENT_REMINDER.search(text):
        return "reminder"
    if INTENT_TOP.search(text):
        return "query_top"
    # "aaj kitna udhaar gaya" is a question. "aaj Sharma ji ko 200 udhaar"
    # is a credit that happens to mention today, so require a question word
    # and reject sentences that give goods *to* someone.
    if INTENT_TODAY.search(text) and re.search(r"kitna|gaya|gaye|hua|hisaab|total", text) and not re.search(r"\bko\b", text):
        return "query_today"
    if INTENT_TOTAL.search(text):
        return "query_total"
    if INTENT_BALANCE.search(text):
        return "query_balance"
    if INTENT_PAYMENT.search(text):
        return "payment"
    if INTENT_CREDIT.search(text):
        return "credit"
    if amount is not None and customer and re.search(r"\bne\b", text):
        return "payment"
    if amount is not None and customer:
        return "credit"
    if customer and re.search(r"\b(baaki|khata|hisaab)\b", text):
        return "query_balance"
    return "unknown"


def missing_fields(intent: str, customer: str | None, amount: int | None) -> list[str]:
    missing: list[str] = []
    needs_customer = {"credit", "payment", "query_balance", "reminder"}
    needs_amount = {"credit", "payment"}
    if intent in needs_customer and not customer:
        missing.append("customer")
    if intent in needs_amount and amount is None:
        missing.append("amount")
    return missing


def _strip_customer(text: str, customer: str | None) -> str:
    if not customer:
        return text
    pattern = re.escape(customer.lower()) + r"\s*(?:ko|ne|se|ka|ki)?"
    return re.sub(pattern, " ", text, count=1)


def _strip_intent_words(text: str) -> str:
    text = re.sub(
        r"\b(udhaar|udhar|de diye|de diya|jama kar diye|jama|vasool|likh do|jod do|"
        r"ke khate mein|khate mein|khate me|yaad dila do|yaad dilao|rupaye|rupay|"
        r"rupees|rupee|please|plz|ko|ne|se|ka|ki|ke|mein|me|par|pe|hai|hain)\b",
        " ",
        text,
    )
    return re.sub(r"\s+", " ", text).strip(" ,")


def extract_items(text: str) -> list[dict]:
    cleaned = _strip_intent_words(text)
    if not cleaned:
        return []
    segments = re.split(r"\s+(?:aur|and)\s+|\s*,\s*", cleaned)
    items: list[dict] = []
    for segment in segments:
        segment = segment.strip(" ,")
        if not segment:
            continue
        match = ITEM_RE.match(segment)
        if match:
            name = prettify_item(match.group("name"))
            if not name or _bad_name(name.lower()):
                continue
            unit_raw = match.group("unit")
            items.append(
                {
                    "name": name,
                    "qty": parse_qty(match.group("qty")) or 1,
                    "unit": UNITS.get(unit_raw, unit_raw) if unit_raw else None,
                }
            )
            continue
        # A bare product word left after the amount was removed: "cheeni".
        if re.fullmatch(r"[a-z][a-z0-9]*(?:\s+[a-z][a-z0-9]*){0,2}", segment) and not _bad_name(segment):
            items.append({"name": prettify_item(segment), "qty": 1, "unit": None})
    return items


def parse_hinglish(text: str) -> Parsed:
    raw = (text or "").strip()
    normal = normalize(raw)
    if not normal:
        return Parsed(intent="unknown", missing=[], raw=raw)

    customer = extract_customer(normal)
    amount, without_amount = extract_amount(normal)
    intent = detect_intent(normal, customer, amount)
    item_source = _strip_customer(without_amount, customer)
    items = extract_items(item_source) if intent in {"credit", "payment", "unknown"} else []
    # A pure question should not pick up stray nouns as goods.
    if intent not in {"credit", "payment"}:
        items = []
    missing = missing_fields(intent, customer, amount)
    # Money with no verb is not assumed to be udhaar. Ask which type it is.
    if intent == "unknown" and amount is not None:
        missing = ["type"]
    return Parsed(
        intent=intent,
        customer=customer,
        amount=amount,
        items=items,
        missing=missing,
        raw=raw,
    )


def looks_like_name(text: str) -> bool:
    normal = normalize(text)
    if not normal or re.search(r"\d", normal):
        return False
    tokens = [tok for tok in normal.split() if tok not in {"ji", "bhai", "bhaiya"}]
    if not tokens or len(normal.split()) > 4:
        return False
    if any(tok in {"nahi", "nahin", "haan", "han", "cancel", "rok", "roko"} for tok in tokens):
        return False
    return not _bad_name(" ".join(tokens))


def is_cancel_phrase(text: str) -> bool:
    normal = normalize(text)
    return normal in {"nahi", "nahin", "cancel", "rehne do", "rok do", "chhodo", "chodo", "mat likho"}
