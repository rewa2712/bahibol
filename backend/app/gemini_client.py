"""One Gemini call that both transcribes Hindi/Hinglish audio and parses it.

Used only when GEMINI_API_KEY is set. The key is read from the environment at
call time and is never logged. If the model returns junk, the rule parser
still gets the transcript.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request

from app.numbers import MAX_RUPEES
from app.parser import Parsed, missing_fields, parse_hinglish, prettify_item, prettify_name

ALLOWED_INTENTS = {
    "credit",
    "payment",
    "query_balance",
    "query_today",
    "query_top",
    "query_total",
    "reminder",
    "undo",
    "unknown",
}

PROMPT = """You are BahiBol, a ledger clerk for an Indian kirana shop.
Listen to the shop owner's Hindi or Hinglish speech and return ONLY JSON:
{
  "transcript": "what they said, in the same language",
  "intent": "credit|payment|query_balance|query_today|query_top|query_total|reminder|undo|unknown",
  "customer": "name with ji/bhai if spoken, else null",
  "amount": 240,
  "items": [{"name": "cheeni", "qty": 2, "unit": "kilo"}],
  "confidence": "high|low"
}
Rules:
- credit means udhaar (goods given, money still owed). payment means the customer paid.
- query_balance: how much one customer still owes. query_today: udhaar given today.
- query_top: who owes the most. query_total: sum of everyone's balance.
- reminder: ask to remind a customer. undo: delete the last entry.
- Do not invent a customer or an amount. Use null when it was not spoken.
- qty is a number. unit is kilo, litre, packet, bottle, gram, or null.
- amount is whole rupees, or null.
"""


class GeminiError(RuntimeError):
    """A safe, key-free description of a Gemini failure."""


def gemini_configured() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise GeminiError("Gemini ne JSON nahi diya.") from None
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise GeminiError("Gemini ka jawab JSON object nahi tha.")
    return data


def _coerce_amount(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        amount = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    if amount <= 0 or amount > MAX_RUPEES:
        return None
    return amount


def _coerce_items(raw) -> list[dict]:
    items: list[dict] = []
    if not isinstance(raw, list):
        return items
    for entry in raw:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        try:
            qty = float(entry.get("qty") or 1)
        except (TypeError, ValueError):
            qty = 1
        if qty <= 0:
            qty = 1
        unit = entry.get("unit") or None
        if isinstance(unit, str):
            unit = unit.strip().lower() or None
        items.append({"name": prettify_item(str(entry["name"])), "qty": qty, "unit": unit})
    return items


def model_to_parsed(obj: dict) -> Parsed:
    intent = str(obj.get("intent") or "unknown").strip().lower()
    if intent not in ALLOWED_INTENTS:
        intent = "unknown"
    customer = obj.get("customer")
    if isinstance(customer, str) and customer.strip():
        customer = prettify_name(customer.strip())
    else:
        customer = None
    amount = _coerce_amount(obj.get("amount"))
    items = _coerce_items(obj.get("items"))
    if intent not in {"credit", "payment"}:
        items = []
    missing = missing_fields(intent, customer, amount)
    if intent == "unknown" and amount is not None:
        missing = ["type"]
    return Parsed(
        intent=intent,
        customer=customer,
        amount=amount,
        items=items,
        missing=missing,
        raw=str(obj.get("transcript") or ""),
    )


def choose_parse(model_obj: dict) -> tuple[str, Parsed]:
    """Prefer the rule parser when it already understood the transcript.

    Gemini's job in that case is the transcript. Its JSON is used when the
    rules miss the intent or leave more fields empty.
    """
    transcript = str(model_obj.get("transcript") or "").strip()
    model_parsed = model_to_parsed(model_obj)
    if not transcript:
        return transcript, model_parsed
    rule = parse_hinglish(transcript)
    if rule.intent != "unknown" and len(rule.missing) <= len(model_parsed.missing):
        return transcript, rule
    if model_parsed.intent == "unknown":
        return transcript, rule
    return transcript, model_parsed


def transcribe_and_parse(audio: bytes, mime: str) -> tuple[str, Parsed]:
    if not gemini_configured():
        raise GeminiError("GEMINI_API_KEY set nahi hai.")
    if not audio:
        raise GeminiError("Khali recording aayi.")
    primary = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    models = [primary]
    if "gemini-2.0-flash" not in primary:
        models.append("gemini-2.0-flash")
    last_error: Exception | None = None
    for model in models:
        try:
            text = _generate(model, audio, mime or "audio/webm")
            return choose_parse(extract_json(text))
        except GeminiError:
            raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError) as exc:
            last_error = exc
            continue
        except urllib.error.HTTPError as exc:
            last_error = exc
            # A bad model name or a transient 429/5xx: try the fallback model.
            if exc.code in {400, 404, 429, 500, 502, 503, 504}:
                continue
            break
    raise GeminiError("Gemini se jawab nahi aaya. Likh kar bhejein.") from last_error


def _generate(model: str, audio: bytes, mime: str) -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": PROMPT},
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(audio).decode("ascii"),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError:
        raise
    except urllib.error.URLError as exc:
        raise GeminiError("Gemini tak network nahi pahuncha.") from exc
    return payload["candidates"][0]["content"]["parts"][0]["text"]
