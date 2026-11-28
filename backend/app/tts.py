"""Hindi speech via gTTS, cached on disk. Callers fall back to the browser."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path


class SpeechError(RuntimeError):
    pass


def _cache_dir() -> Path:
    folder = Path(os.environ.get("BAHIBOL_TTS_DIR", "/tmp/bahibol-tts"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def synthesize(text: str) -> bytes:
    spoken = " ".join((text or "").split())
    if not spoken:
        raise SpeechError("Bolne ke liye koi line nahi hai.")
    spoken = spoken[:400]
    target = _cache_dir() / f"{hashlib.sha256(spoken.encode('utf-8')).hexdigest()[:24]}.mp3"
    if target.exists() and target.stat().st_size > 200:
        return target.read_bytes()
    try:
        from gtts import gTTS
    except ImportError as exc:
        raise SpeechError("gTTS install nahi hai.") from exc
    buffer = io.BytesIO()
    try:
        gTTS(text=spoken, lang="hi").write_to_fp(buffer)
    except Exception as exc:  # gTTS raises several URL/HTTP errors
        raise SpeechError("Hindi awaaz ban nahi payi.") from exc
    data = buffer.getvalue()
    if not data:
        raise SpeechError("Khali audio aayi.")
    target.write_bytes(data)
    return data
