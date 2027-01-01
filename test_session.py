"""Offline tests for the live-call layer, with a fake Twilio and a fake LLM."""
import asyncio
import json
import time

import session as session_module
from engine import Understanding
from session import Session


def run(scenario, understand=None, **options):
    """Runs an async scenario(session, sent) and returns (sent messages, call records)."""
    sent, records = [], []

    def labels(call, heard, text):          # fake LLM: the patient line is the labels
        u = Understanding()
        for word in text.split():
            key, _, value = word.partition("=")
            if key in ("birth_year", "slot_choice"):
                setattr(u, key, int(value))
            elif key == "switch_to":
                u.switch_to = value
            else:
                u.intents.append(key)
        return u, 1

    async def main():
        async def send(m):
            sent.append(m)
        s = Session(send, understand or labels, records.append, **options)
        await s.on_message({"type": "setup", "callSid": "CA1",
                            "customParameters": {"patient": "ramesh", "lang": "en"}})
        await scenario(s, sent)
        await s.on_disconnect()
    asyncio.run(main())
    return sent, records


async def say(s, text):
    await s.on_message({"type": "prompt", "voicePrompt": text, "last": True})
    await s.task


async def info(s, name, value):
    await s.on_message({"type": "info", "name": name, "value": value})


def texts(sent):
    return [m["token"] for m in sent if m["type"] == "text"]


def test_full_call_books_then_ends_only_after_last_line_is_spoken():
    async def scenario(s, sent):
        for line in ("yes", "birth_year=1964", "yes", "slot_choice=1", "yes"):
            await say(s, line)
        assert sent[-1]["type"] == "text" and sent[-1]["interruptible"] is False
        await info(s, "agentSpeaking", "off")       # left over from the previous reply
        assert sent[-1]["type"] == "text"
        await info(s, "agentSpeaking", "on")
        await info(s, "agentSpeaking", "off")
        assert json.loads(sent[-1]["handoffData"])["status"] == "booked"
    sent, records = run(scenario)
    assert sum(m["type"] == "end" for m in sent) == 1
    assert records[0]["outcome"]["status"] == "booked" and records[0]["sms_text"]


def test_cutting_off_the_explanation_means_it_is_still_explained():
    async def scenario(s, sent):
        await say(s, "yes")
        await say(s, "birth_year=1964")
        await s.on_message({"type": "interrupt", "utteranceUntilInterrupt": "Thank you, Ramesh. The"})
        assert s.heard == "Thank you, Ramesh. The"
        await say(s, "who_are_you")
        assert "marked for a check" in texts(sent)[-1]
        await say(s, "cost")
        assert "marked for a check" not in texts(sent)[-1]      # said once, not every time
    _, records = run(scenario)
    assert records[0]["interruptions"] == 1


def test_late_interruption_does_not_repeat_the_explanation():
    async def scenario(s, sent):
        await say(s, "yes")
        await say(s, "birth_year=1964")
        await s.on_message({"type": "interrupt", "utteranceUntilInterrupt": texts(sent)[-1][:-10]})
        await say(s, "cost")
        assert "marked for a check" not in texts(sent)[-1]
    run(scenario)


def test_speech_in_two_parts_gets_one_answer():
    seen = []

    def slow(call, heard, text):
        seen.append(text)
        time.sleep(0.1)
        return Understanding(["yes"]), 100

    async def scenario(s, sent):
        await s.on_message({"type": "prompt", "voicePrompt": "haan", "last": True})
        await asyncio.sleep(0.02)
        await s.on_message({"type": "prompt", "voicePrompt": "bol raha hoon", "last": True})
        await s.task
        assert len(texts(sent)) == 2                # opening plus one reply
    run(scenario, slow)
    assert seen == ["haan", "haan bol raha hoon"]


def test_language_switch_changes_voice_before_speaking():
    async def scenario(s, sent):
        await say(s, "switch_to=hi")
        assert [m["type"] for m in sent[-2:]] == ["language", "text"]
        assert sent[-2]["ttsLanguage"] == sent[-2]["transcriptionLanguage"] == sent[-1]["lang"] == "hi-IN"
    run(scenario)


def test_llm_failure_asks_again_then_hands_to_a_human():
    def broken(call, heard, text):
        raise RuntimeError("503")

    async def scenario(s, sent):
        for _ in range(3):
            await say(s, "hello")
    _, records = run(scenario, broken)
    assert records[0]["outcome"]["status"] == "escalated"


def test_llm_timeout_does_not_hang_the_call(monkeypatch):
    monkeypatch.setattr(session_module, "LLM_TIMEOUT_S", 0.02)

    def stuck(call, heard, text):
        time.sleep(0.1)

    async def scenario(s, sent):
        await say(s, "hello")
        assert "did not catch" in texts(sent)[-1]
    run(scenario, stuck)


def test_silence_reprompts_and_then_gives_up():
    async def scenario(s, sent):
        for _ in range(3):
            await info(s, "agentSpeaking", "on")
            await info(s, "agentSpeaking", "off")
            await asyncio.sleep(0.05)
    _, records = run(scenario, silence_s=0.01)
    assert records[0]["outcome"]["health_worker_flags"] == ["not_understood"]


def test_no_silence_prompt_while_patient_is_talking():
    async def scenario(s, sent):
        await info(s, "agentSpeaking", "on")
        await info(s, "agentSpeaking", "off")
        await info(s, "clientSpeaking", "on")
        await asyncio.sleep(0.05)
        assert len(texts(sent)) == 1
    run(scenario, silence_s=0.01)


def test_no_silence_prompt_if_the_speaking_fallback_fires_mid_sentence():
    async def scenario(s, sent):
        await info(s, "clientSpeaking", "on")
        await s.done_speaking()
        await asyncio.sleep(0.05)
        assert len(texts(sent)) == 1
    run(scenario, silence_s=0.01)


def test_hang_up_is_recorded_once_as_early():
    async def scenario(s, sent):
        await s.on_disconnect()
    _, records = run(scenario)
    assert len(records) == 1 and records[0]["early_hang_up"]


def test_voice_to_voice_time_is_recorded():
    async def scenario(s, sent):
        await info(s, "clientSpeaking", "on")
        await info(s, "clientSpeaking", "off")
        await say(s, "yes")
        await info(s, "agentSpeaking", "on")
    _, records = run(scenario)
    assert records[0]["turns"][1]["voice_to_voice_ms"] >= 0


def test_unknown_patient_is_rejected():
    async def main():
        sent = []

        async def send(m):
            sent.append(m)
        s = Session(send, None, None)
        await s.on_message({"type": "setup", "callSid": "CA1", "customParameters": {"patient": "nobody"}})
        await s.on_message({"type": "prompt", "voicePrompt": "hi", "last": True})
        await s.on_disconnect()
        assert sent == [{"type": "end"}]
    asyncio.run(main())
