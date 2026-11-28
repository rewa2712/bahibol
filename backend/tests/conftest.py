"""Each test gets an empty SQLite file and no Gemini key."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_root = Path(tempfile.mkdtemp(prefix="bahibol-test-"))
os.environ["BAHIBOL_DB"] = str(_root / "test.db")
os.environ["BAHIBOL_SEED"] = "0"
os.environ["BAHIBOL_TTS_DIR"] = str(_root / "tts")
os.environ.pop("GEMINI_API_KEY", None)

import pytest

from app.db import db_path, init_db


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = db_path()
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix) if suffix else path
        if candidate.exists():
            candidate.unlink()
    init_db()
    yield
