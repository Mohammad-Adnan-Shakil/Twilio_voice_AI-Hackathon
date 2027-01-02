"""Simulated patients, hospital and slots. Nothing here is a real person or place of care."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

HOSPITAL = {
    "name": {"en": "the DRISHTI Referral Eye Centre", "hi": "दृष्टि रेफ़रल आई सेंटर"},
    "town": {"en": "Kolar", "hi": "कोलार"},
    "address": {"en": "Main Road, Kolar (demo address)", "hi": "मेन रोड, कोलार (डेमो पता)"},
}

# call_type: first | recall (refused once) | noshow (booked, did not attend)
# The village must differ from the camp town: the opening says the camp town aloud,
# so it would give away the identity answer.
PATIENTS = {
    "ramesh": {
        "name": {"en": "Ramesh", "hi": "रमेश"}, "birth_year": 1964,
        "village": {"en": "Nandagudi", "hi": "नंदगुडी"},
        "camp": {"en": "Hosakote", "hi": "होसकोटे"}, "camp_days_ago": 20, "call_type": "first",
    },
    "lakshmi": {
        "name": {"en": "Lakshmi", "hi": "लक्ष्मी"}, "birth_year": 1969,
        "village": {"en": "Sulibele", "hi": "सुलिबेले"},
        "camp": {"en": "Hosakote", "hi": "होसकोटे"}, "camp_days_ago": 23, "call_type": "recall",
    },
    "salim": {
        "name": {"en": "Salim", "hi": "सलीम"}, "birth_year": 1958,
        "village": {"en": "Vemgal", "hi": "वेमगल"},
        "camp": {"en": "Malur", "hi": "मालूर"}, "camp_days_ago": 30, "call_type": "noshow",
    },
}

DAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई",
             "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
HOURS_HI = ["", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह"]


def say_date(d, lang):
    return f"{d.day} {MONTHS_HI[d.month - 1]}" if lang == "hi" else f"{d.day} {d:%B}"


def say_slot(dt, lang):
    """Spoken slot. Only whole and half hours are supported."""
    if dt.minute not in (0, 30):
        raise ValueError("slots must start on the hour or half hour")
    h12 = dt.hour % 12 or 12
    if lang == "hi":
        part = "सुबह" if dt.hour < 12 else "दोपहर" if dt.hour < 16 else "शाम"
        if dt.minute == 0:
            t = HOURS_HI[h12]
        else:
            t = {1: "डेढ़", 2: "ढाई"}.get(h12, f"साढ़े {HOURS_HI[h12]}")
        return f"{DAYS_HI[dt.weekday()]}, {say_date(dt, lang)}, {part} {t} बजे"
    part = "morning" if dt.hour < 12 else "afternoon" if dt.hour < 16 else "evening"
    t = f"{h12}:30" if dt.minute else f"{h12} o'clock"
    return f"{dt:%A}, {say_date(dt, lang)}, at {t} in the {part}"


def today_in_india():
    """The server may run on US time, but the patients do not."""
    return datetime.now(IST).date()


def make_slots(today=None, full=()):
    """Three pairs: within about a week, the week after, and about a month out (harvest, work).

    `full` holds start times that cannot take more patients; the next free weekday is used instead.
    """
    today = today or today_in_india()
    picked = []
    for days_ahead, hour, minute in ((4, 10, 30), (7, 14, 0), (11, 9, 30), (14, 14, 30), (28, 10, 30), (31, 14, 0)):
        d = today + timedelta(days=days_ahead)
        start = datetime(d.year, d.month, d.day, hour, minute)
        while start.weekday() >= 5 or start in full or start in picked:
            start += timedelta(days=1)
        picked.append(start)
    picked.sort()
    return [tuple(picked[0:2]), tuple(picked[2:4]), tuple(picked[4:6])]
