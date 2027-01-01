"""Play the patient in your terminal.

  python chat.py                          Ramesh, English
  python chat.py --lang hi                Hindi
  python chat.py --patient lakshmi        re-call after a refusal
  python chat.py --patient salim          re-call after a missed visit

Type as the patient (English, Hindi or Hinglish). Empty line = silence. Ctrl+C = hang up.
Skip Gemini by typing labels:  /yes   /no /cost   /year=1964   /slot=1   /lang=hi
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from data import PATIENTS
from engine import INTENTS, Call, Understanding

for stream in (sys.stdin, sys.stdout):
    stream.reconfigure(encoding="utf-8")


def from_labels(text):
    u = Understanding()
    for token in text.split():
        key, _, value = token.lstrip("/").partition("=")
        if key in INTENTS:
            u.intents.append(key)
        elif key == "year" and value.isdigit():
            u.birth_year = int(value)
        elif key == "slot" and value in ("1", "2"):
            u.slot_choice = int(value)
        elif key == "village" and value:
            u.village = value
        elif key == "time" and value:
            u.callback_time = value
        elif key == "lang" and value in ("en", "hi"):
            u.switch_to = value
        else:
            raise ValueError(f"unknown label {token}. Labels: {', '.join(INTENTS)}")
    return u


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patient", choices=PATIENTS, default="ramesh")
    ap.add_argument("--lang", choices=["en", "hi"], default="en")
    args = ap.parse_args()

    p = PATIENTS[args.patient]
    print(f"[patient {p['name']['en']}: born {p['birth_year']}, village {p['village']['en']}, "
          f"call type {p['call_type']}]\n")
    call = Call(p, args.lang)
    reply = call.start()
    log = [{"agent": reply.text, "lines": reply.line_ids}]
    print(f"AGENT: {reply.text}\n")

    while not reply.end:
        try:
            said = input("YOU:   ").strip()
        except (KeyboardInterrupt, EOFError):
            call.hang_up()
            print("\n[patient hung up]")
            break
        ms = None
        try:
            if not said:
                u = Understanding(["unclear"])
            elif said.startswith("/"):
                u = from_labels(said)
            else:
                from nlu import understand
                u, ms = understand(call, reply.text, said)
        except Exception as e:
            print(f"[not processed, say it again] {e}\n")
            continue
        reply = call.handle(u)
        found = {k: v for k, v in vars(u).items() if v}
        print(f"       [{found} | {ms if ms is not None else '-'} ms | now {call.state}]")
        print(f"AGENT: {reply.text}\n")
        log.append({"patient": said, "understood": found, "llm_ms": ms,
                    "agent": reply.text, "lines": reply.line_ids})

    if call.sms():
        print(f"SMS:   {call.sms()}\n")
    print("OUTCOME:", json.dumps(call.outcome, ensure_ascii=False, indent=2))
    Path("logs").mkdir(exist_ok=True)
    path = Path("logs") / f"{datetime.now():%Y%m%d-%H%M%S}-{args.patient}.json"
    path.write_text(json.dumps({"outcome": call.outcome, "turns": log}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
