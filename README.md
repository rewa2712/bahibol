# BahiBol

BahiBol is a voice-first **bahi-khata** for Indian kirana and small-shop owners who speak Hindi or Hinglish. The owner holds a mic button and talks the way they already talk at the counter:

> Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar

The app writes the credit, names the new balance out loud, and keeps the khata in SQLite. The same screen takes payments, balance questions, a “who owes the most?” question, a reminder the owner must approve before it is marked sent, and a spoken undo.

Built for the Scaler x Wispr **Build Out Loud** hackathon, Round 2. The code in this repository was written for that round. It is not a copied starter template.

## The problem

A lot of neighbourhood shops still keep udhaar in a paper bahi, or in a WhatsApp chat that is hard to total. The owner is behind the counter, often with one hand full, and does not want to type a form in English. They need to say the customer, the goods, and the amount, then hear the new total back. If the name or the amount was unclear, the app should ask once — not guess and dirty the book.

## Demo flow

Open the app (URL below). With no API key you are in **DEMO MODE**: five customers are already in the book, and a rule-based Hinglish parser runs the whole flow from typed text or the sample-phrase chips.

Sharma ji starts at **910**. This script is the one the screen is built around:

1. **Udhaar likho** — `Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar`  
   Reply: `Sharma ji ke khate mein 240 jod diye, ab total 1,150`
2. **Jama** — `Sharma ji ne 500 de diye`  
   Reply: `Sharma ji se 500 jama kar diye, ab baaki 650`
3. **Baaki** — `Sharma ji ka kitna baaki hai?`
4. **Aaj ka udhaar** — `Aaj kitna udhaar gaya?` (Ramesh’s seeded 220, plus anything you added today)
5. **Sabse zyada** — `Sabse zyada kiska baaki hai?` (Gupta ji, 1,500, until someone overtakes him)
6. **Yaad dilao** — `Sharma ji ko yaad dila do`  
   A draft appears with **Bhejo** and **Roko**. Nothing is marked sent until you press Bhejo.
7. **Undo** — `Last wala hata do` removes only the latest entry.

If you say `240 rupaye udhaar` with no name, BahiBol asks `Kis customer ke naam pe likhun?` and waits. `500 rupaye` with no verb asks `Yeh udhaar hai ya jama?` A settled customer (Verma ji) is not nudged.

**Bhejo** copies the reminder text (when the browser allows clipboard) and marks it sent in *this* khata. It does not call WhatsApp or SMS. Those APIs are paid and out of scope. The owner can paste the line into WhatsApp themselves.

There is also a typed box, **Likh kar bhejo**, and a big hold-to-talk mic. Without a Gemini key the mic uses the browser’s Hindi speech recognition when the browser has it (Chrome’s `webkitSpeechRecognition`, `hi-IN`). If that is missing, the toast tells you to type or tap a sample phrase. The ledger never pretends it heard something it did not.

## Run it

Docker is the path the judges asked for. From a fresh clone:

```bash
docker compose up --build
```

Then open **[http://localhost:8000](http://localhost:8000)**.

No `.env` file is required. The main screen loads with the demo banner and the seeded khata.

Useful checks:

```bash
curl -s http://localhost:8000/api/health
curl -s http://localhost:8000/api/status
```

`demo_mode` is `true` when `GEMINI_API_KEY` is empty.

Run the tests inside the same image:

```bash
docker compose run --rm --entrypoint pytest bahibol -q
```

### Without Docker

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=backend uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```bash
pytest
```

The database file is `data/bahibol.db` locally and `/data/bahibol.db` in the container (a named volume, `bahibol-data`). The shop book survives a restart. **Demo wapas lao** on the banner wipes it back to the five sample customers.

## Environment

Copy `.env.example` to `.env` only if you want Gemini. Do not commit `.env`.

| Variable | Required | What it does |
| --- | --- | --- |
| `GEMINI_API_KEY` | No | Free-tier key from [Google AI Studio](https://aistudio.google.com/apikey). When set, one Gemini call transcribes the mic audio and returns the ledger JSON. When unset, demo mode. |
| `GEMINI_MODEL` | No | Defaults to `gemini-2.5-flash`. If that model name is rejected, the server tries `gemini-2.0-flash` once. |
| `PORT` | No | Defaults to `8000`. The process binds `0.0.0.0`. |
| `BAHIBOL_DB` | No | SQLite path. Docker sets `/data/bahibol.db`. |
| `BAHIBOL_SEED` | No | Set to `0` to start with an empty book. Tests do this. The app otherwise seeds when the customer table is empty. |
| `BAHIBOL_TTS_DIR` | No | Disk cache for gTTS mp3 files. Defaults to `/tmp/bahibol-tts`. |

`docker compose` reads `GEMINI_API_KEY` from the shell or from a `.env` file next to `docker-compose.yml` if you create one. An empty value stays in demo mode.

## Architecture

```mermaid
flowchart TD
  owner[Shop owner]
  ui[Chat and Khata screens]
  mic[Hold-to-talk mic]
  api[FastAPI]
  gemini[Gemini flash one call]
  rules[Hinglish rule parser]
  book[Ledger and fuzzy match]
  db[(SQLite)]
  voice[gTTS Hindi mp3]
  browser[Browser speechSynthesis hi-IN]

  owner --> ui
  ui --> mic
  ui -->|typed text or sample phrase| api
  mic -->|audio, only if key is set| api
  mic -->|browser transcript if no key| api
  api -->|key present| gemini
  gemini -->|transcript plus JSON| rules
  api -->|demo mode| rules
  rules --> book
  book --> db
  book -->|Hindi reply| ui
  ui --> voice
  voice -->|network or quota failure| browser
```

One utterance goes through `parse` → maybe one follow-up question → SQLite. Balances are not stored as a single number that can drift. Every balance is `sum(credits) - sum(payments)` over entries that have not been undone. “Today” uses the date in `Asia/Kolkata`.

Names are matched on a key with honorifics (`ji`, `bhai`, …) stripped, then `difflib`. An exact or clearly closer khata is reused. Two close names produce a question instead of a silent merge. A brand-new name on an udhaar or a payment opens a khata. A question about someone who is not in the book does not create them.

## Dependencies, and what happens if they get costly or go down

Everything here is free. There is no Stripe, Twilio, WhatsApp Business, or paid speech vendor.

| Piece | Role | If it costs money or dies |
| --- | --- | --- |
| **Google Gemini** free tier (`gemini-2.5-flash`, fallback `gemini-2.0-flash`) | One `generateContent` call: audio in, transcript + ledger JSON out | No key, quota, or network: demo mode keeps working from typed text, sample phrases, and (in Chrome) the browser’s own Hindi recogniser. The server does not invent a transcript. |
| **Rule parser** in this repo | Demo mode, and the checker in front of Gemini’s JSON | Always local. Unusual slang gets one short question instead of a wrong entry. |
| **gTTS** | Hindi mp3 for the reply | Needs a network call to Google’s unofficial translate-TTS endpoint. If it fails, the browser speaks the same line with `speechSynthesis` (`hi-IN`). The text reply is on screen either way. |
| **SQLite** | The book | A file on a Docker volume. No hosted database to expire or bill. |
| **FastAPI + the static page** | The product | No CDN and no build step. `docker compose up` is enough. |

Reminder delivery is deliberately local. Marking a draft **sent** is an owner approval in the ledger, not a message that leaves the machine. That stays free even if a WhatsApp API would not.

## Screens

Mobile-first, one column, large type, high contrast. Two tabs: **Baat** (the chat) and **Khata** (customers and balances). The mic is the biggest control. The typing box is always there so the flow can be tested without a microphone.

![Chat in demo mode, with the seeded welcome and the mic](docs/screenshots/chat-demo.png)

![Khata list with balances](docs/screenshots/ledger.png)

![Sharma ji's entries, newest first](docs/screenshots/ledger-open.png)

![After an udhaar, a payment, a balance answer, and a reminder draft waiting for Bhejo](docs/screenshots/flow.png)

## Tests

`pytest` covers the parser (items, amounts, missing name, missing amount, unclear type), ledger math, fuzzy names, the seeded book, today / top / total answers, reminder status staying `draft` until send, spoken undo, and the HTTP demo flow (three new entries, a payment, a balance, an approved reminder) with no API key.

## Layout

```
docker-compose.yml
Dockerfile
backend/app/     parser, ledger, dialog, Gemini, gTTS, FastAPI
backend/tests/
frontend/        index.html, styles.css, app.js
```

## Limits

- One shop, one book, no login. Fine for a counter phone on the shop Wi-Fi. Not fine as a multi-tenant product.
- The demo parser expects the kind of sentence a shopkeeper actually says (`naam + ko/ne`, a quantity, `rupaye`, `udhaar` / `de diye`). Poetry and heavy code-mixing can miss, and then it asks.
- Server-side transcription exists only with a free Gemini key. The mic still records audio either way; without the key it cannot transcribe that file on the server.
- Hindi speech from gTTS needs outbound network at the moment someone speaks a new sentence. Replies are cached as mp3 after the first success. `speechSynthesis` depends on the phone having a Hindi voice.
- Amounts are whole rupees. A figure above 50 lakh is rejected and asked again, so a phone number is not stored as udhaar.
- **Bhejo** does not message the customer.
