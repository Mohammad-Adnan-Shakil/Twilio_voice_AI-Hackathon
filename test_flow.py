"""Offline tests: every path through the call, no API key needed.  Run: python -m pytest -q"""
import random
import re
from datetime import date, datetime

import pytest

from data import PATIENTS, say_slot
from engine import ANSWERABLE, CONCERNS, DONE, INTENTS, QUESTION, Call, Understanding, language_switch
from script import LINES

TODAY = date(2027, 1, 4)
# Words that would reveal a result to the wrong person.
RESULT_WORDS = re.compile(r"photo|diabet|specialist|marked|फ़ोटो|डायबिटीज़|विशेषज्ञ", re.I)


def U(*intents, **kw):
    return Understanding(list(intents), **kw)


def new(patient="ramesh", lang="en"):
    c = Call(PATIENTS[patient], lang, TODAY)
    c.start()
    return c


def verified(patient="ramesh", lang="en"):
    c = new(patient, lang)
    c.handle(U("yes"))
    c.handle(U(birth_year=PATIENTS[patient]["birth_year"]))
    assert c.verified
    return c


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_happy_path_books_and_sends_sms(lang):
    c = verified(lang=lang)
    assert c.handle(U("yes")).line_ids == ["offer", "q_slot"]
    assert c.handle(U(slot_choice=2)).line_ids == ["q_confirm"]
    r = c.handle(U("yes"))
    assert r.end and c.outcome["status"] == "booked"
    assert c.outcome["slot"] == "2027-01-11T14:00:00"
    assert say_slot(datetime(2027, 1, 11, 14), lang) in c.sms()
    assert not RESULT_WORDS.search(c.sms())


@pytest.mark.parametrize("concern", CONCERNS)
def test_concern_answered_twice_then_human(concern):
    c = verified()
    assert c.handle(U(concern)).line_ids == [f"{concern}_1", "q_book_again"]
    assert c.handle(U("no", concern)).line_ids == [f"{concern}_2", "q_book_again"]
    c.handle(U(concern))
    assert c.outcome["status"] == "escalated" and c.outcome["concerns"] == [concern]


def test_concern_plus_yes_answers_then_offers():
    assert verified().handle(U("cost", "yes")).line_ids == ["cost_1", "offer", "q_slot"]


def test_refusal_asks_why_once_then_recalls_once():
    c = verified()
    assert c.handle(U("no")).line_ids == ["q_reason"]
    c.handle(U("no"))
    assert (c.outcome["status"], c.outcome["next_action"]) == ("refused", "recall_in_3_days")
    c = verified("lakshmi")
    c.handle(U("no")); c.handle(U("no"))
    assert c.outcome["next_action"] == "health_worker_call"


def test_noshow_call_has_its_own_explanation():
    c = new("salim"); c.handle(U("yes"))
    assert c.handle(U(birth_year=1958)).line_ids == ["explain_noshow", "q_book"]


def test_wrong_identity_twice_reveals_nothing():
    c = new(); c.handle(U("yes"))
    said = [c.handle(U(birth_year=1990)).text, c.handle(U(village="Mysuru")).text]
    assert c.outcome["status"] == "escalated" and not c.verified
    assert not any(RESULT_WORDS.search(s) for s in said)


@pytest.mark.parametrize("village", ["nandagudi", "Nandgudi", "Nandagudi ", "नंदगुडी"])
def test_village_spelling_variants_pass(village):
    c = new(); c.handle(U("yes")); c.handle(U(village=village))
    assert c.verified


def test_identity_answer_is_never_the_camp_named_in_the_opening():
    for p in PATIENTS.values():
        c = Call(p, "en", TODAY); c.start(); c.handle(U("yes"))
        c.handle(U(village=p["camp"]["en"]))
        assert not c.verified


def test_not_here_and_wrong_number_reveal_nothing():
    c = new()
    assert c.handle(U("not_here")).line_ids == ["not_here", "q_callback"]
    assert c.handle(U(callback_time="tonight")).end
    assert c.outcome["status"] == "callback"
    c = new(); c.handle(U("no", "wrong_number"))
    assert c.outcome["status"] == "wrong_number"


@pytest.mark.parametrize("intent,status", [
    ("emergency", "escalated"), ("human", "escalated"), ("do_not_call", "do_not_call")])
def test_safety_exits_work_in_every_state(intent, status):
    steps = [U("yes"), U(birth_year=1964), U("yes"), U(slot_choice=1)]
    for n in range(len(steps) + 1):
        c = new()
        for s in steps[:n]:
            c.handle(s)
        assert c.handle(U(intent)).end and c.outcome["status"] == status


def test_medical_question_goes_to_human_but_booking_continues():
    c = verified()
    assert c.handle(U("medical")).line_ids == ["medical_1", "q_book_again"]
    c.handle(U("yes")); c.handle(U(slot_choice=1)); c.handle(U("yes"))
    assert (c.outcome["status"], c.outcome["next_action"]) == ("booked", "health_worker_call")


def test_call_back_later():
    c = verified()
    assert c.handle(U("later")).line_ids == ["callback_ack", "q_callback"]
    c.handle(U("later", callback_time="tomorrow 6 pm"))
    assert c.outcome["callback_time"] == "tomorrow 6 pm"


def test_slots_rejected_until_none_left():
    c = verified(); c.handle(U("yes"))
    assert c.handle(U("no")).line_ids == ["offer_more", "q_slot"]
    c.handle(U("no")); c.handle(U("no"))
    assert c.outcome["health_worker_flags"] == ["no_slot_fits"]


def test_change_of_mind_at_confirm():
    c = verified(); c.handle(U("yes")); c.handle(U(slot_choice=1))
    first = c.slot
    c.handle(U("no", slot_choice=2))
    assert c.slot != first and c.state == "CONFIRM"


def test_language_switch_repeats_last_line_in_new_language():
    c = verified()
    r = c.handle(U(switch_to="hi"))
    assert r.lang == "hi" and r.line_ids == ["explain_first", "q_book"]


@pytest.mark.parametrize("call_lang,spoken,asked,said,expected", [
    # the real Hindi call from 1 Jan that kept flipping to English
    ("hi", "hi", None, "mera gaon nandagudi hai", None),
    ("hi", "hi", None, "mujhe toh saaf dikhta hai", None),
    ("hi", "hi", None, "mera beta decide karega", None),
    ("hi", "en", None, "okay yes", None),
    ("hi", "mixed", None, "haan okay book kar do please", None),
    ("en", "unknown", None, "1964", None),
    ("en", "hi", None, "mujhe samajh nahi aa raha", "hi"),
    ("hi", "en", None, "I do not understand this", "en"),
    ("en", "en", "hi", "Hindi please", "hi"),
    ("hi", "hi", "hi", "Hindi mein boliye", None),
])
def test_language_switch_rule(call_lang, spoken, asked, said, expected):
    assert language_switch(call_lang, spoken, asked, said) == expected


def test_three_misses_escalate():
    c = new(); c.handle(U("unclear")); c.handle(U("unclear")); c.handle(U("unclear"))
    assert c.outcome["health_worker_flags"] == ["not_understood"]


def test_hang_up_is_logged_with_stage():
    c = new(); c.hang_up()
    assert c.outcome["status"] == "hung_up" and c.outcome["hung_up_in"] == "OPENING"


def test_hindi_times():
    assert "साढ़े दस" in say_slot(datetime(2027, 1, 8, 10, 30), "hi")
    assert "ढाई" in say_slot(datetime(2027, 1, 8, 14, 30), "hi")


def test_script_is_complete_and_safe():
    needed = {f"{i}_{n}" for i in ANSWERABLE for n in (1, 2)} | set(QUESTION.values()) | {"q_book"}
    assert needed <= set(LINES)
    banned = re.compile(r"you have (diabetic|retinopathy)|you will (go blind|lose)|guarantee|cure|"
                        r"\bdose|insulin|free of (cost|charge)|ठीक हो जाएगा|अंधे|मुफ़्त|इंसुलिन", re.I)
    for line_id, text in LINES.items():
        assert text["en"] and text["hi"], line_id
        assert set(re.findall(r"{\w+}", text["en"])) == set(re.findall(r"{\w+}", text["hi"])), line_id
        assert not banned.search(text["en"] + text["hi"]), line_id


def test_random_calls_always_end_and_never_leak():
    rng = random.Random(7)
    for _ in range(5000):
        c = new(rng.choice(list(PATIENTS)), rng.choice(["en", "hi"]))
        while c.state != DONE:
            r = c.handle(Understanding(
                rng.sample(INTENTS, rng.randint(0, 3)),
                birth_year=rng.choice([None, None, None, 1990, c.p["birth_year"]]),
                slot_choice=rng.choice([None, None, 1, 2]),
                callback_time=rng.choice([None, None, None, "tonight"]),
                switch_to=rng.choice([None, None, None, "en", "hi"])))
            assert "{" not in r.text
            if not c.verified:
                assert not RESULT_WORDS.search(r.text), r.line_ids
        assert c.outcome["status"] and c.outcome["next_action"]
        if c.outcome["status"] == "booked":
            assert c.verified and c.outcome["slot"]


def test_bench_cases_are_valid():
    import bench
    for stage, lang, said, must, must_not, fields, *_ in bench.CASES:
        bench.setup(stage, lang)
        assert must | must_not <= set(INTENTS) and not must & must_not, said
        assert must or must_not or fields, said
