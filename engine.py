"""Call flow as a state machine. Input: what the patient meant. Output: scripted lines.

No network, no LLM, no Twilio, so every path can be tested offline.
"""
from dataclasses import dataclass, field
from datetime import timedelta
from difflib import SequenceMatcher
from typing import Optional

from data import HOSPITAL, make_slots, say_date, say_slot, today_in_india
from script import LINES

OPENING, IDENTITY, CONSENT, REASON = "OPENING", "IDENTITY", "CONSENT", "REASON"
SLOT, CONFIRM, CALLBACK, DONE = "SLOT", "CONFIRM", "CALLBACK", "DONE"

QUESTION = {OPENING: "q_opening", IDENTITY: "q_identity", CONSENT: "q_book_again", REASON: "q_reason",
            SLOT: "q_slot", CONFIRM: "q_confirm", CALLBACK: "q_callback"}

CONCERNS = ("cost", "travel", "sees_fine", "fear", "family", "busy")
ANSWERABLE = CONCERNS + ("what_found", "who_are_you", "medical")
INTENTS = ("yes", "no") + ANSWERABLE + (
    "emergency", "human", "later", "already_seen", "wrong_number",
    "not_here", "do_not_call", "repeat", "unclear")

MAX_TURNS = 30  # no call can loop forever


@dataclass
class Understanding:
    intents: list = field(default_factory=list)
    birth_year: Optional[int] = None
    village: Optional[str] = None
    slot_choice: Optional[int] = None      # 1 or 2
    callback_time: Optional[str] = None    # logged, never spoken
    switch_to: Optional[str] = None        # "en" or "hi"


def language_switch(call_lang, spoken, asked, utterance):
    """Which language to switch to, or None. Decided in code, not by the LLM.

    Switch when the patient asks, or speaks a real sentence (4+ words) in the other language.
    Short or mixed replies never switch: Hindi speakers say "okay", "yes", "time" all the time.
    """
    if asked in ("en", "hi"):
        return asked if asked != call_lang else None
    if spoken in ("en", "hi") and spoken != call_lang and len(utterance.split()) >= 4:
        return spoken
    return None


@dataclass
class Reply:
    text: str
    lang: str
    line_ids: list
    end: bool


class Call:
    def __init__(self, patient, lang="en", today=None):
        self.p = patient
        self.lang = lang
        self.today = today or today_in_india()
        self.pairs = make_slots(self.today)
        self.pair = 0
        self.slot = None
        self.state = OPENING
        self.verified = False
        self.id_attempts = 0
        self.misses = 0
        self.turns = 0
        self.asked_reason = False
        self.asked_callback = 0
        self.counts = {}
        self.last_ids = []
        self.owes_explanation = False
        self.outcome = {"status": None, "next_action": None, "concerns": [],
                        "health_worker_flags": [], "slot": None, "callback_time": None}

    # ---------- speaking ----------
    def render(self, line_id, lang=None):
        g = lang or self.lang
        s1, s2 = self.pairs[self.pair]
        return LINES[line_id][g].format(
            name=self.p["name"][g], camp=self.p["camp"][g],
            camp_date=say_date(self.today - timedelta(days=self.p["camp_days_ago"]), g),
            hospital=HOSPITAL["name"][g], hospital_town=HOSPITAL["town"][g],
            hospital_address=HOSPITAL["address"][g],
            slot1=say_slot(s1, g), slot2=say_slot(s2, g),
            slot=say_slot(self.slot, g) if self.slot else "")

    def say(self, *ids):
        if self.owes_explanation and self.state == CONSENT and "q_book_again" in ids:
            ids = [*ids[:-1], "explain_short", ids[-1]]
            self.owes_explanation = False
        self.last_ids = list(ids)
        return Reply(" ".join(self.render(i) for i in ids), self.lang, list(ids), self.state == DONE)

    def interrupted(self, heard):
        """The patient cut in. `heard` is the part of the last reply that was actually spoken.

        Nobody should be asked to book before hearing why, so a cut-off explanation is owed.
        """
        first = self.last_ids[0] if self.last_ids else ""
        if first.startswith("explain_") and len(heard) < 0.7 * len(self.render(first)):
            self.owes_explanation = True

    def finish(self, status, next_action, *ids):
        self.state = DONE
        self.outcome.update(status=status, next_action=next_action)
        return self.say(*ids)

    def escalate(self, why, line="escalate"):
        self.flag(why)
        return self.finish("escalated", "health_worker_call", line)

    def flag(self, why):
        if why not in self.outcome["health_worker_flags"]:
            self.outcome["health_worker_flags"].append(why)

    def sms(self):
        return self.render("sms") if self.outcome["status"] == "booked" else None

    def start(self):
        return self.say("opening", "q_opening")

    def hang_up(self):
        """Patient dropped the call before it finished."""
        if self.state != DONE:
            self.outcome.update(status="hung_up", next_action="retry_call", hung_up_in=self.state)
            self.state = DONE

    # ---------- one patient turn ----------
    def handle(self, u: Understanding) -> Reply:
        if self.state == DONE:
            raise RuntimeError("call already ended")
        self.turns += 1
        got = set(u.intents)

        # Safety and the patient's wishes come before everything, at any point in the call.
        if u.switch_to in ("en", "hi"):
            switched = u.switch_to != self.lang
            self.lang = u.switch_to
        else:
            switched = False
        if "emergency" in got:
            return self.escalate("emergency", "emergency")
        if "do_not_call" in got:
            return self.finish("do_not_call", "none", "do_not_call")
        if "human" in got:
            return self.escalate("asked_for_human", "human")
        if self.turns >= MAX_TURNS:
            return self.escalate("call_too_long")
        if not self.verified and "wrong_number" in got:
            return self.finish("wrong_number", "fix_phone_number", "wrong_number")

        has_data = bool(u.birth_year or u.village or u.slot_choice or u.callback_time)
        meaning = got - {"unclear", "repeat"}
        if "repeat" in got or (switched and not meaning and not has_data):
            return self.say(*self.last_ids)
        if not meaning and not has_data:
            return self.missed()

        if not self.verified and "not_here" in got:
            return self.ask_callback(u, "not_here")
        if "later" in got and self.state != CALLBACK:
            return self.ask_callback(u, "callback_ack")
        if self.state == CALLBACK:
            return self.on_callback(u, got)
        if not self.verified:
            return self.before_identity(u, got)
        if "already_seen" in got:
            return self.finish("already_seen", "health_worker_verify", "already_seen")
        return self.after_identity(u, got)

    def missed(self):
        self.misses += 1
        if self.misses >= 3:
            return self.escalate("not_understood")
        return self.say("unclear", QUESTION[self.state])

    def over_limit(self, key, limit=2):
        """True once the same thing has already been answered `limit` times."""
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key] > limit

    # ---------- before identity: nothing about a result may be said ----------
    def before_identity(self, u, got):
        if u.birth_year or u.village:
            if self.matches(u):
                self.verified, self.state, self.misses = True, CONSENT, 0
                return self.say(f"explain_{self.p['call_type']}", "q_book")
            return self.identity_miss("identity_retry")
        if "who_are_you" in got:
            if self.over_limit("who_are_you"):
                return self.escalate("does_not_trust_call")
            return self.say(f"who_are_you_{self.counts['who_are_you']}", QUESTION[self.state])
        if self.state == OPENING:
            if "yes" in got:
                self.state, self.misses = IDENTITY, 0
                return self.say("q_identity")
            if "no" in got:
                return self.ask_callback(u, "not_here")
        elif "no" in got:
            return self.identity_miss("identity_why")
        elif got == {"yes"}:
            return self.missed()
        if self.over_limit("gate"):
            return self.escalate("identity_not_confirmed", "identity_failed")
        return self.say("gate", QUESTION[self.state])

    def identity_miss(self, line):
        self.state = IDENTITY
        self.id_attempts += 1
        if self.id_attempts >= 2:
            return self.escalate("identity_not_confirmed", "identity_failed")
        return self.say(line, "q_identity")

    def matches(self, u):
        # Decided here in code, never by the LLM.
        if u.birth_year:
            return u.birth_year == self.p["birth_year"]
        said = u.village.strip().lower()
        if said == self.p["village"]["hi"]:
            return True
        return SequenceMatcher(None, said, self.p["village"]["en"].lower()).ratio() >= 0.75

    # ---------- after identity ----------
    def after_identity(self, u, got):
        answers = []
        for intent in [i for i in u.intents if i in ANSWERABLE][:2]:
            if self.over_limit(intent):
                return self.escalate(f"repeated_{intent}")
            answers.append(f"{intent}_{self.counts[intent]}")
            if intent in CONCERNS and intent not in self.outcome["concerns"]:
                self.outcome["concerns"].append(intent)
            if intent == "medical":
                self.flag("medical_question")
            if intent in ("cost", "travel") and self.counts[intent] == 2:
                self.flag(f"call_about_{intent}")
        if answers:
            self.misses = 0

        if self.state in (CONSENT, REASON):
            if "yes" in got and "no" not in got:
                return self.offer(answers)
            if answers:  # "no, it costs too much" is a concern, not a refusal
                self.state = CONSENT
                return self.say(*answers, "q_book_again")
            if "no" in got:
                if self.asked_reason:
                    return self.refuse()
                self.asked_reason, self.state = True, REASON
                return self.say("q_reason")
            return self.missed()

        if self.state == SLOT:
            if u.slot_choice in (1, 2):
                return self.choose(u.slot_choice, answers)
            if answers:
                return self.say(*answers, "q_slot")
            if "no" in got:
                if self.pair + 1 >= len(self.pairs):
                    self.flag("no_slot_fits")
                    return self.finish("escalated", "health_worker_call", "no_slots")
                self.pair += 1
                self.misses = 0
                return self.say("offer_more", "q_slot")
            return self.missed()

        # CONFIRM
        picked = self.pairs[self.pair][u.slot_choice - 1] if u.slot_choice in (1, 2) else None
        if picked and picked != self.slot:
            return self.choose(u.slot_choice, answers)
        if "no" in got:
            self.slot, self.state = None, SLOT
            return self.say(*answers, "offer", "q_slot")
        if "yes" in got or picked:
            self.outcome["slot"] = self.slot.isoformat()
            action = "health_worker_call" if self.outcome["health_worker_flags"] else "remind_before_visit"
            return self.finish("booked", action, *answers, "booked")
        if answers:
            return self.say(*answers, "q_confirm")
        return self.missed()

    def offer(self, answers):
        self.state, self.misses = SLOT, 0
        return self.say(*answers, "offer", "q_slot")

    def choose(self, n, answers):
        self.slot, self.state, self.misses = self.pairs[self.pair][n - 1], CONFIRM, 0
        return self.say(*answers, "q_confirm")

    # ---------- the database has the last word on a booking ----------
    def slot_lost(self, full):
        """Someone else took the last place while the patient was deciding."""
        self.pairs, self.pair, self.slot, self.state = make_slots(self.today, full), 0, None, SLOT
        self.outcome.update(status=None, next_action=None, slot=None)
        return self.say("slot_taken", "offer", "q_slot")

    def booking_not_saved(self):
        """Never tell a patient they are booked unless it is stored."""
        self.outcome["slot"] = None
        return self.escalate("booking_not_saved", "booking_failed")

    def refuse(self):
        if self.p["call_type"] == "first":
            return self.finish("refused", "recall_in_3_days", "refused_recall")
        return self.finish("refused", "health_worker_call", "refused_final")

    # ---------- call back later ----------
    def ask_callback(self, u, ack):
        if u.callback_time:
            self.outcome["callback_time"] = u.callback_time
            return self.finish("callback", "recall_at_requested_time", "callback_done")
        self.state, self.asked_callback = CALLBACK, 1
        return self.say(ack, "q_callback")

    def on_callback(self, u, got):
        if u.callback_time:
            return self.ask_callback(u, "callback_ack")
        if self.verified and got & set(CONCERNS):   # they kept talking: carry on
            self.state = CONSENT
            return self.after_identity(u, got)
        if self.verified and "no" in got:
            return self.refuse()
        if self.asked_callback >= 2 or "no" in got:
            self.outcome["callback_time"] = "tomorrow morning"
            return self.finish("callback", "recall_at_requested_time", "callback_default")
        self.asked_callback += 1
        return self.say("q_callback")
