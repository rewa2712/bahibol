"""HTTP surface: demo mode, the main screen, and one full shop flow."""

from fastapi.testclient import TestClient

from app.gemini_client import choose_parse, extract_json
from app.main import app
from app.seed import seed_demo

client = TestClient(app)


def test_health_and_home_screen_without_a_key():
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True

    status = client.get("/api/status")
    assert status.status_code == 200
    body = status.json()
    assert body["demo_mode"] is True
    assert body["gemini"] is False

    page = client.get("/")
    assert page.status_code == 200
    html = page.text
    assert "BahiBol" in html
    assert 'id="mic"' in html
    assert "Khata" in html

    samples = client.get("/api/samples")
    assert samples.status_code == 200
    labels = {row["label"] for row in samples.json()["samples"]}
    assert "Udhaar likho" in labels
    assert "Yaad dilao" in labels


def test_audio_without_a_key_does_not_invent_a_transcript():
    response = client.post(
        "/api/turn/audio",
        files={"file": ("clip.webm", b"not-really-audio", "audio/webm")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["error"] == "key_not_set"
    assert "key" in body["assistant_message"]["text"].lower() or "Gemini" in body["assistant_message"]["text"]


def test_demo_flow_add_pay_ask_remind():
    seed_demo()
    credit = client.post(
        "/api/turn",
        json={"text": "Sharma ji ko 2 kilo cheeni aur ek Fortune tel, 240 rupaye udhaar"},
    )
    assert credit.status_code == 200
    assert credit.json()["reminder"] is None
    assert "1,150" in credit.json()["assistant_message"]["text"]

    second = client.post("/api/turn", json={"text": "Khan bhai ko 1 packet chai, 80 rupaye udhaar"})
    assert second.status_code == 200
    assert "580" in second.json()["assistant_message"]["text"]

    third = client.post("/api/turn", json={"text": "Ramesh ko 40 rupaye udhaar"})
    assert third.status_code == 200
    assert "260" in third.json()["assistant_message"]["text"]

    paid = client.post("/api/turn", json={"text": "Sharma ji ne 500 de diye"})
    assert paid.json()["assistant_message"]["text"] == "Sharma ji se 500 jama kar diye, ab baaki 650"

    balance = client.post("/api/turn", json={"text": "Sharma ji ka kitna baaki hai?"})
    assert "650" in balance.json()["assistant_message"]["text"]

    draft = client.post("/api/turn", json={"text": "Sharma ji ko yaad dila do"})
    reminder = draft.json()["reminder"]
    assert reminder["status"] == "draft"
    assert "650" in reminder["message"]

    sent = client.post(f"/api/reminders/{reminder['reminder_id']}/send")
    assert sent.status_code == 200
    assert sent.json()["reminder"]["status"] == "sent"

    book = client.get("/api/customers")
    assert book.status_code == 200
    by_name = {row["name"]: row["balance"] for row in book.json()["customers"]}
    assert by_name["Sharma ji"] == 650
    assert by_name["Khan bhai"] == 580
    assert by_name["Ramesh"] == 260


def test_reset_restores_the_sample_book():
    seed_demo()
    client.post("/api/turn", json={"text": "Sharma ji ko 10 rupaye udhaar"})
    reset = client.post("/api/demo/reset")
    assert reset.status_code == 200
    by_name = {row["name"]: row["balance"] for row in reset.json()["customers"]}
    assert by_name["Sharma ji"] == 910
    assert len(by_name) == 5


def test_gemini_json_falls_back_to_rules_on_the_transcript():
    raw = """```json
    {"transcript": "Sharma ji ne 500 de diye", "intent": "unknown", "customer": null, "amount": null, "items": []}
    ```"""
    data = extract_json(raw)
    transcript, parsed = choose_parse(data)
    assert transcript == "Sharma ji ne 500 de diye"
    assert parsed.intent == "payment"
    assert parsed.amount == 500
    assert parsed.customer == "Sharma ji"


def test_model_json_is_used_when_rules_cannot_see_an_intent():
    # A transcript the rules treat as unknown, with a filled model object.
    transcript, parsed = choose_parse(
        {
            "transcript": "wahi purana wala",
            "intent": "undo",
            "customer": None,
            "amount": None,
            "items": [],
        }
    )
    assert transcript == "wahi purana wala"
    assert parsed.intent == "undo"
