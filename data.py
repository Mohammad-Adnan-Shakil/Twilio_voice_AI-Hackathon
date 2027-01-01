"""Simulated patients, hospital and slots. Nothing here is a real person or place of care."""
from datetime import date, datetime, timedelta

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


def make_slots(today=None):
    """Three pairs: within about a week, the week after, and about a month out (harvest, work)."""
    today = today or date.today()

    def weekday(days_ahead):
        d = today + timedelta(days=days_ahead)
        while d.weekday() >= 5:
            d += timedelta(days=1)
        return d

    def at(days_ahead, h, m):
        d = weekday(days_ahead)
        return datetime(d.year, d.month, d.day, h, m)

    return [(at(4, 10, 30), at(7, 14, 0)),
            (at(11, 9, 30), at(14, 14, 30)),
            (at(28, 10, 30), at(31, 14, 0))]
