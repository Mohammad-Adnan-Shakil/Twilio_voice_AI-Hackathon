"""One live call: Twilio Conversation Relay messages in, messages out.

Knows nothing about FastAPI or Gemini, so it can be tested without either.
"""
import asyncio
import json
import time
from datetime import datetime

from data import IST, PATIENTS, make_slots
from engine import Call, Understanding

LOCALE = {"en": "en-IN", "hi": "hi-IN"}
LLM_TRIES = 2
LLM_TIMEOUT_S = 4          # per try: on a phone, a late answer is a wrong answer
SILENCE_S = 8              # quiet this long after the agent stops talking counts as a miss
CHARS_PER_S = 13           # rough speaking speed, used only if speaking events never arrive
EARLY_HANG_UP_S = 10
DB_TIMEOUT_S = 5
CALL_TYPES = ("first", "recall", "noshow")


class Session:
    def __init__(self, send, understand, on_finish, send_sms=None, reserve=None, full_slots=None,
                 silence_s=SILENCE_S, chars_per_s=CHARS_PER_S):
        self.send = send                # async function(dict)
        self.understand = understand    # blocking function(call, heard, text) -> (Understanding, ms)
        self.on_finish = on_finish      # function(record)
        self.send_sms = send_sms        # blocking function(number, text) -> status
        self.reserve = reserve          # blocking function(call_sid, patient, slot) -> bool
        self.full_slots = full_slots    # blocking function() -> set of start times
        self.slots_task = None
        self.reserving = False
        self.number = None
        self.sms_task = None
        self.sms_status = None
        self.silence_s = silence_s
        self.chars_per_s = chars_per_s
        self.call = None
        self.call_sid = None
        self.turns = []
        self.heard = ""                 # what the patient actually heard of the last reply
        self.voice_lang = None
        self.task = None
        self.thinking = False
        self.pending = ""
        self.speak_timer = None
        self.silence_timer = None
        self.agent_talking = False
        self.patient_talking = False
        self.ending = False
        self.end_sent = False
        self.closed = False
        self.patient_stopped_at = None
        self.interruptions = 0

    # ---------- messages from Twilio ----------
    async def on_message(self, m):
        kind = m.get("type")
        if kind == "setup":
            await self.on_setup(m)
        elif self.call is None:
            return
        elif kind == "prompt":
            if m.get("last", True):
                await self.on_prompt(m.get("voicePrompt", ""))
        elif kind == "interrupt":
            self.on_interrupt(m.get("utteranceUntilInterrupt") or "")
        elif kind == "info":
            await self.on_info(m.get("name"), str(m.get("value")).lower() in ("on", "true"))
        elif kind == "error":
            print(f"[twilio error] {m.get('description')}")

    async def on_setup(self, m):
        if self.call is not None:
            return
        given = m.get("customParameters") or {}
        patient, lang = given.get("patient"), given.get("lang", "en")
        self.call_sid = m.get("callSid") or m.get("sessionId") or "unknown"
        kind = given.get("kind") or PATIENTS.get(patient, {}).get("call_type")
        if patient not in PATIENTS or lang not in LOCALE or kind not in CALL_TYPES:
            print(f"[rejected] patient={patient!r} lang={lang!r}")
            await self.send({"type": "end"})
            return
        number = m.get("to") if m.get("direction", "").startswith("outbound") else m.get("from")
        self.channel = ("fake" if self.call_sid.startswith("CAfake") else
                        "browser" if (m.get("from") or "").startswith("client:") else "phone")
        self.number = number if (number or "").startswith("+") else None    # None for browser calls
        self.patient = patient
        self.started = time.monotonic()
        self.started_at = datetime.now(IST).isoformat(timespec="seconds")
        self.call_type = kind
        self.call = Call({**PATIENTS[patient], "call_type": kind}, lang)
        self.voice_lang = lang          # the TwiML already started the call in this language
        reply = self.call.start()
        self.turns.append({"agent": reply.text, "lines": reply.line_ids})
        await self.speak(reply)
        if self.full_slots:
            self.slots_task = asyncio.create_task(self.load_slots())

    async def load_slots(self):
        """Runs during the opening, so the patient never waits for the database."""
        try:
            full = await asyncio.to_thread(self.full_slots)
        except Exception as e:
            print(f"[slots not loaded] {type(e).__name__}: {e}"[:200])
            return
        if self.call.state in ("OPENING", "IDENTITY", "CONSENT"):
            self.call.pairs = make_slots(self.call.today, full)

    async def on_prompt(self, text):
        self.patient_talking = False
        text = text.strip()
        if not text or self.ending:
            return
        self.cancel("silence_timer")
        if self.task and self.thinking:     # they kept talking: answer both parts together
            self.task.cancel()
            text = f"{self.pending} {text}"
        self.pending, self.thinking = text, True
        self.task = asyncio.create_task(self.turn(text, time.monotonic()))

    def on_interrupt(self, heard):
        if self.ending:
            return
        self.interruptions += 1
        self.heard = heard                  # forget the part that was never spoken
        self.call.interrupted(heard)
        self.turns[-1]["interrupted_after"] = heard
        self.agent_talking = False
        self.cancel("speak_timer")
        self.wait_for_patient()

    async def on_info(self, name, on):
        now = time.monotonic()
        if name == "clientSpeaking":
            self.patient_talking = on
            if on:
                self.cancel("silence_timer")
            else:
                self.patient_stopped_at = now
                self.wait_for_patient()
        elif name == "agentSpeaking":
            if on:
                self.agent_talking = True
                if self.patient_stopped_at and "patient" in self.turns[-1]:
                    self.turns[-1].setdefault(
                        "voice_to_voice_ms", round((now - self.patient_stopped_at) * 1000))
                self.patient_stopped_at = None
            elif self.agent_talking:        # ignore an "off" left over from an older reply
                await self.done_speaking()

    async def on_disconnect(self):
        if self.closed:
            return
        self.closed = True
        if self.reserving:
            busy = [t for t in (self.task, self.silence_timer) if t]
            await asyncio.wait(busy, timeout=2 * DB_TIMEOUT_S)
        for name in ("silence_timer", "speak_timer", "task", "slots_task"):
            self.cancel(name)
        if self.call is None:
            return
        self.call.hang_up()
        ended = time.monotonic()
        if self.sms_task:
            await asyncio.wait([self.sms_task], timeout=10)
        seconds = round(ended - self.started, 1)
        status = self.call.outcome["status"]
        await asyncio.to_thread(self.on_finish, {
            "call_sid": self.call_sid, "patient": self.patient, "call_type": self.call_type,
            "channel": self.channel, "language": self.call.lang,
            "started_at": self.started_at, "seconds": seconds,
            "early_hang_up": status == "hung_up" and seconds < EARLY_HANG_UP_S,
            "interruptions": self.interruptions, "outcome": self.call.outcome,
            "number_ends": self.number[-4:] if self.number else None,   # never the full number
            "sms_text": self.call.sms(), "sms_status": self.sms_status, "turns": self.turns})

    # ---------- one turn ----------
    async def turn(self, text, received):
        u, llm_ms, error = await self.ask(text)
        # No awaits between here and speak(): the call state changes in one go.
        self.thinking, self.pending = False, ""
        await self.reply_to(u, {"patient": text, "llm_ms": llm_ms, "error": error}, received)

    async def ask(self, text):
        error = None
        for _ in range(LLM_TRIES):
            try:
                u, ms = await asyncio.wait_for(
                    asyncio.to_thread(self.understand, self.call, self.heard, text), LLM_TIMEOUT_S)
                return u, ms, None
            except Exception as e:
                error = f"{type(e).__name__}: {e}"[:200]
                print(f"[llm failed] {error}")
        return Understanding(["unclear"]), None, error   # asks again; the third time, a human calls

    async def reply_to(self, u, entry, received):
        if self.ending or self.closed:
            return
        reply = self.call.handle(u)
        if self.call.outcome["status"] == "booked" and self.reserve:
            reply = await self.confirm_booking(reply)
        entry.update(understood={k: v for k, v in vars(u).items() if v}, stage=self.call.state,
                     agent=reply.text, lines=reply.line_ids)
        self.turns.append(entry)
        if self.call.sms() and self.sms_task is None:
            self.sms_task = asyncio.create_task(self.text_patient(self.call.sms()))
        if self.closed:                 # hung up while the booking was being saved
            return
        await self.speak(reply)
        entry["server_ms"] = round((time.monotonic() - received) * 1000)

    async def confirm_booking(self, reply):
        """Saves the booking first, then says it. Returns the line that is actually true."""
        self.ending = self.reserving = True     # ignore speech until this is settled
        try:
            saved = await asyncio.wait_for(asyncio.to_thread(
                self.reserve, self.call_sid, self.patient, self.call.slot), DB_TIMEOUT_S)
            if saved:
                return reply
            full = await asyncio.wait_for(asyncio.to_thread(self.full_slots), DB_TIMEOUT_S)
            return self.call.slot_lost(full)
        except Exception as e:
            print(f"[booking not saved] {type(e).__name__}: {e}"[:200])
            return self.call.booking_not_saved()
        finally:
            self.reserving = False

    async def text_patient(self, text):
        if not (self.send_sms and self.number):
            self.sms_status = "not sent: no phone number on this call"
            return
        try:
            self.sms_status = await asyncio.to_thread(self.send_sms, self.number, text)
        except Exception as e:
            self.sms_status = f"failed: {type(e).__name__}: {e}"[:200]
        print(f"[sms] {self.sms_status}")

    async def on_silence(self):
        await asyncio.sleep(self.silence_s)
        self.silence_timer = None
        await self.reply_to(Understanding(["unclear"]), {"patient": "[silence]"}, time.monotonic())

    # ---------- speaking ----------
    async def speak(self, reply):
        self.cancel("speak_timer")
        self.cancel("silence_timer")
        self.ending = reply.end
        self.heard = reply.text
        self.agent_talking = False
        if reply.lang != self.voice_lang:
            code = LOCALE[reply.lang]
            await self.send({"type": "language", "ttsLanguage": code, "transcriptionLanguage": code})
            self.voice_lang = reply.lang
        # The last line of a call (booking, emergency) must be heard in full.
        await self.send({"type": "text", "token": reply.text, "last": True,
                         "lang": LOCALE[reply.lang], "interruptible": not reply.end})
        self.speak_timer = asyncio.create_task(self.assume_spoken(len(reply.text)))

    async def assume_spoken(self, chars):
        """Fallback in case Twilio never says the agent finished speaking."""
        await asyncio.sleep(1.5 * chars / self.chars_per_s + 2)
        self.speak_timer = None
        await self.done_speaking()

    async def done_speaking(self):
        self.cancel("speak_timer")
        self.agent_talking = False
        if not self.ending:
            self.wait_for_patient()
        elif not self.end_sent:
            self.end_sent = True
            o = self.call.outcome
            await self.send({"type": "end", "handoffData": json.dumps(
                {"status": o["status"], "next_action": o["next_action"]})})

    def wait_for_patient(self):
        self.cancel("silence_timer")
        busy = self.thinking or self.agent_talking or self.patient_talking or self.speak_timer
        if not (busy or self.ending or self.closed):
            self.silence_timer = asyncio.create_task(self.on_silence())

    def cancel(self, name):
        task = getattr(self, name)
        if task and task is not asyncio.current_task():
            task.cancel()
        setattr(self, name, None)
