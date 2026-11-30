"""Rupee formatting and Hindi number words for on-screen text and speech."""

from __future__ import annotations

# Spoken Hindi for 0..99. Used both to speak totals and to read number-words
# such as "do sau chaalis rupaye" in the demo parser.
UNDER_100: list[str] = [
    "shunya",
    "ek",
    "do",
    "teen",
    "char",
    "paanch",
    "chhe",
    "saat",
    "aath",
    "nau",
    "das",
    "gyarah",
    "barah",
    "terah",
    "chaudah",
    "pandrah",
    "solah",
    "satrah",
    "atharah",
    "unnis",
    "bees",
    "ikkees",
    "baees",
    "teis",
    "chaubees",
    "pachchees",
    "chhabees",
    "sattaees",
    "atthaees",
    "unatees",
    "tees",
    "ikatees",
    "battees",
    "taintees",
    "chauntees",
    "paintees",
    "chhattees",
    "saintees",
    "adtees",
    "untalis",
    "chaalis",
    "iktalis",
    "bayalis",
    "taintalis",
    "chawalis",
    "paintalis",
    "chhiyalis",
    "saintalis",
    "adtalis",
    "unchaas",
    "pachaas",
    "ikyavan",
    "bavan",
    "tirpan",
    "chauvan",
    "pachpan",
    "chhappan",
    "sattavan",
    "atthavan",
    "unsath",
    "saath",
    "iksath",
    "basath",
    "tirsath",
    "chausath",
    "painsath",
    "chhiyasath",
    "sadsath",
    "adsath",
    "unhattar",
    "sattar",
    "ikhattar",
    "bahattar",
    "tihattar",
    "chauhattar",
    "pachhattar",
    "chhihattar",
    "satattar",
    "athhattar",
    "unasi",
    "assi",
    "ikyasi",
    "bayasi",
    "tirasi",
    "chaurasi",
    "pachasi",
    "chhiyasi",
    "sattasi",
    "athasi",
    "navasi",
    "nabbe",
    "ikyanve",
    "baanve",
    "tiranve",
    "chauranve",
    "pachanve",
    "chhiyanve",
    "sattanve",
    "athanve",
    "ninyanve",
]

# Extra spellings a shopkeeper might actually say.
ALIASES: dict[str, int] = {
    "shunya": 0,
    "zero": 0,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "tin": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "paach": 5,
    "che": 6,
    "chhe": 6,
    "chhah": 6,
    "cheh": 6,
    "saat": 7,
    "saath": 60,  # "saath" is sixty; "saat" is seven. Keep both.
    "aath": 8,
    "ath": 8,
    "nau": 9,
    "das": 10,
    "gyarah": 11,
    "barah": 12,
}

# Rebuild a word->value map from UNDER_100, then let ALIASES override only
# when the alias is not already a real 0..99 word. "saath" is already 60.
WORD_TO_INT: dict[str, int] = {word: value for value, word in enumerate(UNDER_100)}
for word, value in ALIASES.items():
    WORD_TO_INT.setdefault(word, value)

# Quantity words can be fractional. Amounts stay whole rupees.
QTY_WORDS: dict[str, float] = {
    "ek": 1,
    "do": 2,
    "teen": 3,
    "tin": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "che": 6,
    "chhe": 6,
    "chhah": 6,
    "saat": 7,
    "aath": 8,
    "ath": 8,
    "nau": 9,
    "das": 10,
    "aadha": 0.5,
    "adha": 0.5,
    "half": 0.5,
    "dedh": 1.5,
    "dhai": 2.5,
}

MULTIPLIERS: dict[str, int] = {
    "sau": 100,
    "hazaar": 1000,
    "hazar": 1000,
    "hajaar": 1000,
    "lakh": 100000,
    "lac": 100000,
    "crore": 10000000,
}

# A kirana udhaar entry above this is more likely a phone number or a slip
# of the tongue than a real bill. We ask again instead of saving it.
MAX_RUPEES = 5_000_000


def format_inr(amount: int) -> str:
    """Group digits the Indian way: 1,150 and 1,00,000."""
    sign = "-" if int(amount) < 0 else ""
    digits = str(abs(int(amount)))
    if len(digits) <= 3:
        return sign + digits
    head, last3 = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.append(head[-2:])
        head = head[:-2]
    if head:
        groups.append(head)
    groups.reverse()
    return sign + ",".join(groups) + "," + last3


def hindi_amount(amount: int) -> str:
    """Speak a non-negative integer in Hindi (ek hazaar ek sau pachaas)."""
    number = int(amount)
    if number < 0:
        return "minus " + hindi_amount(-number)
    if number < 100:
        return UNDER_100[number]

    parts: list[str] = []
    for scale, label in (
        (10_000_000, "crore"),
        (100_000, "lakh"),
        (1_000, "hazaar"),
        (100, "sau"),
    ):
        if number >= scale:
            count, number = divmod(number, scale)
            parts.append(f"{hindi_amount(count)} {label}")
    if number:
        parts.append(UNDER_100[number])
    return " ".join(parts)


def words_to_number(phrase: str) -> int | None:
    """Parse 'do sau chaalis' or 'paanch sau' into an int.

    Returns None when the phrase is empty or contains a token that is not a
    Hindi number word. Fractional quantity words are rejected here; amounts
    are whole rupees.
    """
    tokens = [tok for tok in phrase.lower().split() if tok not in {"rupaye", "rupay", "rupee", "rupees", "rs", "ka", "ke"}]
    if not tokens:
        return None
    total = 0
    current = 0
    saw_number = False
    for token in tokens:
        if token in MULTIPLIERS:
            if not saw_number and current == 0:
                current = 1
            current *= MULTIPLIERS[token]
            total += current
            current = 0
            saw_number = True
            continue
        value = WORD_TO_INT.get(token)
        if value is None or token in {"aadha", "adha", "dedh", "dhai"}:
            return None
        # "sau" path already handled. A second small number adds, as in
        # "ek sau pachaas" after the multiplier has been flushed.
        current += value
        saw_number = True
    if not saw_number:
        return None
    result = total + current
    if result <= 0 or result > MAX_RUPEES:
        return None
    return result


def parse_qty(token: str) -> float | None:
    token = token.strip().lower()
    if not token:
        return None
    if token in QTY_WORDS:
        return QTY_WORDS[token]
    try:
        value = float(token)
    except ValueError:
        return None
    if value <= 0 or value > 10000:
        return None
    return value
