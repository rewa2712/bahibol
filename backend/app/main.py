"""BahiBol HTTP API and the static chat screen."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.db import init_db
from app.dialog import _finish, approve_reminder, handle_parsed, handle_text, list_messages, reset_book
from app.gemini_client import GeminiError, gemini_configured, transcribe_and_parse
from app.ledger import get_customer, list_customers, list_entries, total_outstanding
from app.parser import SAMPLES
from app.tts import SpeechError, synthesize

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
MAX_AUDIO_BYTES = 8_000_000


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="BahiBol", version=__version__, lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "app": "bahibol", "version": __version__}


@app.get("/api/status")
def status() -> dict:
    customers = list_customers()
    return {
        "demo_mode": not gemini_configured(),
        "gemini": gemini_configured(),
        "version": __version__,
        "customer_count": len(customers),
        "total_due": total_outstanding(),
    }


@app.get("/api/samples")
def samples() -> dict:
    return {"samples": SAMPLES}


@app.get("/api/messages")
def messages() -> dict:
    return {"messages": list_messages()}


@app.get("/api/customers")
def customers() -> dict:
    rows = list_customers()
    return {"customers": rows, "total_due": total_outstanding()}


@app.get("/api/customers/{customer_id}")
def customer_detail(customer_id: int) -> dict:
    customer = get_customer(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Khata nahi mila.")
    return {"customer": customer, "entries": list_entries(customer_id)}


@app.post("/api/turn")
def turn(body: TurnIn) -> dict:
    result = handle_text(body.text)
    result["demo_mode"] = not gemini_configured()
    return result


@app.post("/api/turn/audio")
async def turn_audio(file: UploadFile = File(...)) -> JSONResponse:
    audio = await file.read()
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Recording bahut badi hai.")
    if not gemini_configured():
        # Demo mode has no speech-to-text. Say so instead of inventing a transcript.
        result = _finish(
            "(awaaz)",
            "Gemini key set nahi hai, isliye is recording ka transcript nahi bana. Neeche likho ya sample phrase dabao.",
            "Gemini key set nahi hai. Neeche likh kar bhejein.",
            "info",
            None,
            None,
        )
        result["demo_mode"] = True
        result["error"] = "key_not_set"
        return JSONResponse(result)
    try:
        transcript, parsed = transcribe_and_parse(audio, file.content_type or "audio/webm")
    except GeminiError as exc:
        result = _finish(
            "(awaaz)",
            f"Awaaz samajh nahi aayi. {exc} Likh kar bhejein.",
            "Awaaz samajh nahi aayi. Likh kar bhejein.",
            "error",
            None,
            None,
        )
        result["demo_mode"] = False
        return JSONResponse(result)
    if not transcript:
        transcript = "(awaaz)"
    result = handle_parsed(transcript, parsed)
    result["demo_mode"] = False
    return JSONResponse(result)


@app.post("/api/reminders/{reminder_id}/send")
def send_reminder(reminder_id: int) -> dict:
    result = approve_reminder(reminder_id, send=True)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.post("/api/reminders/{reminder_id}/cancel")
def cancel_reminder(reminder_id: int) -> dict:
    result = approve_reminder(reminder_id, send=False)
    if not result["ok"]:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    reset_book()
    return {"ok": True, "customers": list_customers(), "total_due": total_outstanding()}


@app.get("/api/tts")
def tts(text: str) -> Response:
    if not text.strip():
        raise HTTPException(status_code=400, detail="Khali line.")
    try:
        audio = synthesize(text)
    except SpeechError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(content=audio, media_type="audio/mpeg")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


static_dir = FRONTEND
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


def _port() -> int:
    return int(os.environ.get("PORT", "8000"))
