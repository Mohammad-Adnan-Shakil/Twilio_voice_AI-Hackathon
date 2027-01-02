"""Offline tests for bookings and follow-ups. The SQL itself is tested by: python db.py --setup"""
import asyncio
from datetime import date, datetime

import pytest

import session as session_module
from data import IST, make_slots
from db import callback_due, followup_for
from engine import Understanding
from session import Session

NOW = datetime(2027, 1, 4, 12, tzinfo=IST)


@pytest.mark.parametrize("text,due", [
    ("tomorrow morning", (5, 10)), ("tomorrow evening", (5, 18)), ("this evening", (4, 18)),
    ("tonight", (4, 18)), ("tomorrow afternoon", (5, 14)), ("this morning", (5, 10)),
    ("after harvest", (5, 10)), (None, (5, 10)),
])
def test_callback_time(text, due):
    assert (callback_due(text, NOW).day, callback_due(text, NOW).hour) == due


@pytest.mark.parametrize("action,kind,day", [
    ("recall_in_3_days", "recall", 7), ("retry_call", "first", 5), ("health_worker_call", "human", 4),
    ("remind_before_visit", None, None), ("none", None, None),
])
def test_followup(action, kind, day):
    got = followup_for({"call_type": "first", "outcome": {
        "status": "x", "next_action": action, "health_worker_flags": [], "callback_time": None}}, NOW)
    assert (got and (got[0], got[2].day)) == (kind and (kind, day))


def test_full_slots_are_skipped_and_weekdays_only():
    today = date(2027, 1, 4)
    first = make_slots(today)[0][0]
    slots = [s for pair in make_slots(today, {first}) for s in pair]
    assert first not in slots and len(set(slots)) == 6 and slots == sorted(slots)
    assert all(s.weekday() < 5 for s in slots)


def book(reserve, full=set(), leave_during_save=False):
    """Runs a call up to the patient's final yes. Returns (spoken lines, record)."""
    spoken, records = [], []
    plan = iter([Understanding(["yes"]), Understanding(birth_year=1964), Understanding(["yes"]),
                 Understanding(slot_choice=1), Understanding(["yes"])])

    async def main():
        async def send(m):
            if m["type"] == "text":
                spoken.append(m["token"])
        s = Session(send, lambda *a: (next(plan), 1), records.append,
                    reserve=reserve, full_slots=lambda: full)
        await s.on_message({"type": "setup", "callSid": "CA1", "customParameters": {"patient": "ramesh"}})
        for turn in range(5):
            await s.on_message({"type": "prompt", "voicePrompt": "x", "last": True})
            if leave_during_save and turn == 4:
                await asyncio.sleep(0.05)
            else:
                await s.task
        await s.on_disconnect()
    asyncio.run(main())
    return spoken, records[0]


def test_booking_is_saved_before_it_is_spoken():
    seen = []
    spoken, record = book(lambda sid, patient, slot: seen.append((sid, patient, slot)) or True)
    assert seen[0][:2] == ("CA1", "ramesh") and seen[0][2].isoformat() == record["outcome"]["slot"]
    assert spoken[-1].startswith("It is booked")


def test_taken_slot_offers_others():
    spoken, record = book(lambda *a: False)
    assert "just taken" in spoken[-1] and "I have two times" in spoken[-1]
    assert record["outcome"]["status"] == "hung_up" and record["sms_text"] is None


def test_database_failure_never_claims_a_booking():
    def broken(*a):
        raise ConnectionError("down")
    spoken, record = book(broken)
    assert "could not save" in spoken[-1] and not any("It is booked" in s for s in spoken)
    assert record["outcome"]["status"] == "escalated" and record["outcome"]["slot"] is None


def test_slow_database_never_claims_a_booking(monkeypatch):
    import time
    monkeypatch.setattr(session_module, "DB_TIMEOUT_S", 0.05)
    spoken, _ = book(lambda *a: time.sleep(0.2) or True)
    assert "could not save" in spoken[-1]


def test_hanging_up_while_saving_keeps_the_booking():
    import time
    spoken, record = book(lambda *a: time.sleep(0.2) or True, leave_during_save=True)
    assert record["outcome"]["status"] == "booked" and record["sms_text"]
    assert not any("It is booked" in s for s in spoken)
