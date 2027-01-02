"""Everything that touches the Twilio account: place a call, send an SMS, check signatures.

  python phone.py --check                                   are the .env settings complete?
  python phone.py --to +91XXXXXXXXXX --lang hi              call that number as Ramesh's agent
  python phone.py --to +91XXXXXXXXXX --followup 3           make follow-up call 3 (see: python db.py --followups)
"""
import argparse
import os
import re
from urllib.parse import urlencode

from dotenv import load_dotenv
from twilio.request_validator import RequestValidator
from twilio.rest import Client

load_dotenv()
SETTINGS = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER", "PUBLIC_HOST")
E164 = re.compile(r"\+[1-9]\d{7,14}")


def setting(name):
    return os.getenv(name, "").strip()


def missing():
    return [name for name in SETTINGS if not setting(name)]


def public_host(fallback):
    """The address Twilio reaches us at, such as abc.ngrok-free.app, without https://"""
    return setting("PUBLIC_HOST").removeprefix("https://").rstrip("/") or fallback


def client():
    return Client(setting("TWILIO_ACCOUNT_SID"), setting("TWILIO_AUTH_TOKEN"))


# ---------- signatures: only Twilio may use the server once it is public ----------
def sign(url, form):
    token = setting("TWILIO_AUTH_TOKEN")
    return RequestValidator(token).compute_signature(url, form) if token else ""


def from_twilio(url, form, signature):
    if not setting("TWILIO_AUTH_TOKEN"):
        return not setting("PUBLIC_HOST")   # no token is fine on a laptop, never on a public address
    validator = RequestValidator(setting("TWILIO_AUTH_TOKEN"))
    return bool(signature) and any(validator.validate(u, form, signature) for u in (url, url + "/"))


# ---------- actions ----------
def send_sms(number, text):
    if not setting("TWILIO_PHONE_NUMBER"):
        return "not sent: TWILIO_PHONE_NUMBER is not set"
    message = client().messages.create(to=number, from_=setting("TWILIO_PHONE_NUMBER"), body=text)
    return f"{message.status} ({message.sid})"


def place_call(number, patient, lang, kind="first"):
    url = f"https://{public_host('')}/twiml?{urlencode({'patient': patient, 'lang': lang, 'kind': kind})}"
    call = client().calls.create(to=number, from_=setting("TWILIO_PHONE_NUMBER"), url=url, method="POST")
    return call.sid


def main():
    from data import PATIENTS
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--to")
    ap.add_argument("--patient", choices=PATIENTS, default="ramesh")
    ap.add_argument("--lang", choices=["en", "hi"], default="en")
    ap.add_argument("--followup", type=int)
    args = ap.parse_args()
    for name in SETTINGS:
        print(f"{name}: {'set' if setting(name) else 'MISSING'}")
    if args.check:
        return
    if missing():
        print("Fill in the missing settings in .env first.")
    elif not args.to or not E164.fullmatch(args.to):
        print("Give a full number with country code and no spaces, like --to +919876543210")
    elif args.followup:
        import db
        f = db.get_followup(args.followup)
        if not f or f["status"] != "due" or f["kind"] == "human":
            print("No such follow-up, already done, or one for a health worker.")
            return
        print("Calling:", place_call(args.to, f["patient"], f["language"], f["kind"]))
        db.finish_followup(args.followup)
    else:
        print("Calling:", place_call(args.to, args.patient, args.lang, PATIENTS[args.patient]["call_type"]))


if __name__ == "__main__":
    main()
