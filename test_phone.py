"""Offline tests for signatures, outbound calls and SMS. Nothing reaches Twilio."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import phone
import server
from engine import Understanding
from session import Session


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    for name in phone.SETTINGS:
        monkeypatch.setenv(name, "")
    monkeypatch.setattr(server, "warm_up", lambda: None)


@pytest.fixture
def public(monkeypatch):
    for name, value in zip(phone.SETTINGS, ("ACtest", "secret", "+15005550006", "https://demo.example/")):
        monkeypatch.setenv(name, value)


web = TestClient(server.app)


def test_laptop_without_token_works():
    r = web.get("/twiml?patient=ramesh&lang=hi")
    assert r.status_code == 200 and 'language="hi-IN"' in r.text


def test_public_address_without_token_is_refused(monkeypatch):
    monkeypatch.setenv("PUBLIC_HOST", "demo.example")
    assert web.get("/twiml").status_code == 403


def test_twiml_needs_a_valid_signature(public):
    path, form = "/twiml?patient=ramesh&lang=en", {"CallSid": "CA1", "To": "+15005550009"}
    good = phone.sign("https://demo.example" + path, form)
    r = web.post(path, data=form, headers={"X-Twilio-Signature": good})
    assert r.status_code == 200 and "wss://demo.example/ws" in r.text
    assert web.post(path, data=form).status_code == 403
    assert web.post(path.replace("ramesh", "salim"), data=form,
                    headers={"X-Twilio-Signature": good}).status_code == 403


def test_websocket_needs_a_valid_signature(public):
    with pytest.raises(WebSocketDisconnect):
        with web.websocket_connect("/ws"):
            pass
    good = phone.sign("wss://demo.example/ws", {})
    with web.websocket_connect("/ws", headers={"X-Twilio-Signature": good}) as ws:
        ws.send_json({"type": "setup", "callSid": "CA1", "customParameters": {"patient": "nobody"}})
        assert ws.receive_json() == {"type": "end"}


class FakeTwilio:
    def __init__(self):
        self.sent = {}
        self.calls = self.messages = self

    def create(self, **kw):
        self.sent = kw
        return type("R", (), {"sid": "XX1", "status": "queued"})


def test_call_and_sms_requests(public, monkeypatch):
    fake = FakeTwilio()
    monkeypatch.setattr(phone, "client", lambda: fake)
    phone.place_call("+919876543210", "ramesh", "hi")
    assert fake.sent["url"] == "https://demo.example/twiml?patient=ramesh&lang=hi&kind=first"
    assert phone.send_sms("+919876543210", "hello") == "queued (XX1)"
    assert fake.sent["to"] == "+919876543210" and fake.sent["from_"] == "+15005550006"


def book(send_sms, **setup):
    """Runs a call to a booking and returns its record."""
    records = []
    plan = iter([Understanding(["yes"]), Understanding(birth_year=1964), Understanding(["yes"]),
                 Understanding(slot_choice=1), Understanding(["yes"])])

    async def main():
        async def send(m):
            pass
        s = Session(send, lambda *a: (next(plan), 1), records.append, send_sms)
        await s.on_message({"type": "setup", "callSid": "CA1", **setup,
                            "customParameters": {"patient": "ramesh", "lang": "en"}})
        for _ in range(5):
            await s.on_message({"type": "prompt", "voicePrompt": "x", "last": True})
            await s.task
        await s.on_disconnect()
    asyncio.run(main())
    return records[0]


def test_booking_texts_the_patient_once_and_hides_the_number():
    sent = []
    record = book(lambda to, text: sent.append((to, text)) or "queued",
                  direction="outbound-api", **{"from": "+15005550006", "to": "+919876543210"})
    assert len(sent) == 1 and sent[0][0] == "+919876543210" and "eye check is booked" in sent[0][1]
    assert record["sms_status"] == "queued" and record["number_ends"] == "3210"
    assert "+919876543210" not in str(record)


def test_inbound_call_texts_the_caller():
    sent = []
    book(lambda to, text: sent.append(to) or "queued",
         direction="inbound", **{"from": "+919876543210", "to": "+15005550006"})
    assert sent == ["+919876543210"]


def test_browser_call_and_sms_failure_still_book():
    record = book(lambda *a: "queued", direction="inbound", **{"from": "client:judge", "to": ""})
    assert record["outcome"]["status"] == "booked" and record["sms_status"].startswith("not sent")

    def broken(to, text):
        raise RuntimeError("blocked")
    record = book(broken, direction="inbound", **{"from": "+919876543210", "to": ""})
    assert record["outcome"]["status"] == "booked" and record["sms_status"].startswith("failed")
