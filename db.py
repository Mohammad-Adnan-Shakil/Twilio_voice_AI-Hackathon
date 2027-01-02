"""Calls, bookings and follow-ups in Postgres (Neon).

  python db.py --setup         create the tables and test them
  python db.py --calls         the latest calls
  python db.py --followups     who still needs a call, and why

Full phone numbers are never stored. Without DATABASE_URL the agent still works, but saves files only.
"""
import argparse
import os
import sys
import threading
from datetime import datetime, timedelta

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from data import IST, today_in_india

load_dotenv()
SLOT_CAPACITY = 25      # patients the clinic can see per start time

TABLES = """
create table if not exists calls (
    id bigint generated always as identity primary key,
    call_sid text unique not null,
    patient text not null,
    call_type text not null,
    channel text not null,             -- phone, browser, or fake (test calls, kept out of every metric)
    language text not null,
    started_at timestamptz not null,
    seconds real not null,
    status text not null,
    next_action text not null,
    concerns text[] not null,
    flags text[] not null,
    early_hang_up boolean not null,
    interruptions int not null,
    number_ends text,
    sms_text text,
    sms_status text,
    turns jsonb not null
);
create table if not exists bookings (
    id bigint generated always as identity primary key,
    call_sid text unique not null,
    patient text not null,
    starts_at timestamp not null,      -- clinic time, India
    status text not null default 'booked' check (status in ('booked', 'attended', 'missed')),
    created_at timestamptz not null default now()
);
create index if not exists bookings_starts_at on bookings (starts_at);
create table if not exists followups (
    id bigint generated always as identity primary key,
    call_sid text not null,
    patient text not null,
    language text not null,
    kind text not null check (kind in ('first', 'recall', 'noshow', 'human')),
    reason text not null,
    due_at timestamptz not null,
    status text not null default 'due' check (status in ('due', 'done')),
    unique (call_sid, kind)
);
"""

_pool = None
_lock = threading.Lock()


def enabled():
    return bool(os.getenv("DATABASE_URL", "").strip())


def pool():
    global _pool
    with _lock:
        if _pool is None:
            _pool = ConnectionPool(
                os.environ["DATABASE_URL"].strip(), min_size=1, max_size=5, timeout=10, open=True,
                check=ConnectionPool.check_connection,      # Neon closes idle connections
                kwargs={"row_factory": dict_row, "prepare_threshold": None})
        return _pool


# ---------- bookings ----------
def full_slots():
    if not enabled():
        return set()
    with pool().connection() as c:
        rows = c.execute("select starts_at from bookings where starts_at >= %s group by 1 having count(*) >= %s",
                         (today_in_india(), SLOT_CAPACITY)).fetchall()
    return {r["starts_at"] for r in rows}


def reserve(call_sid, patient, starts_at):
    """True if this call now holds a place. Safe when two patients want the last one."""
    if not enabled():
        return True
    with pool().connection() as c:
        return reserve_on(c, call_sid, patient, starts_at)


def reserve_on(c, call_sid, patient, starts_at):
    c.execute("select pg_advisory_xact_lock(hashtext(%s))", (starts_at.isoformat(),))
    if c.execute("select 1 from bookings where call_sid = %s", (call_sid,)).fetchone():
        return True
    taken = c.execute("select count(*) as n from bookings where starts_at = %s", (starts_at,)).fetchone()["n"]
    if taken >= SLOT_CAPACITY:
        return False
    c.execute("insert into bookings (call_sid, patient, starts_at) values (%s, %s, %s)",
              (call_sid, patient, starts_at))
    return True


# ---------- calls and what happens next ----------
def callback_due(text, now):
    """Turns "tomorrow evening" into a time. Anything unclear means tomorrow at 10."""
    words = (text or "").lower()
    tonight = "tonight" in words
    hour = 18 if tonight or "evening" in words or "night" in words else 14 if "afternoon" in words else 10
    today = tonight or "today" in words or "this " in words
    due = (now + timedelta(days=0 if today else 1)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return due if due > now else due + timedelta(days=1)


def followup_for(record, now):
    """(kind, reason, due) for the next contact after this call, or None."""
    o = record["outcome"]
    action, tomorrow = o["next_action"], callback_due("", now)
    if action == "recall_in_3_days":
        return "recall", "refused", tomorrow + timedelta(days=2)
    if action == "recall_at_requested_time":
        return record["call_type"], f"asked for: {o['callback_time']}", callback_due(o["callback_time"], now)
    if action == "retry_call":
        return record["call_type"], "hung up", tomorrow
    if action in ("health_worker_call", "health_worker_verify", "fix_phone_number"):
        return "human", ", ".join(o["health_worker_flags"]) or o["status"], now
    return None


def save_call(record):
    """Returns False when there is no database."""
    if not enabled():
        return False
    with pool().connection() as c:
        save_on(c, record)
    return True


def save_on(c, r, now=None):
    o = r["outcome"]
    new = c.execute(
        """insert into calls (call_sid, patient, call_type, channel, language, started_at, seconds, status,
               next_action, concerns, flags, early_hang_up, interruptions, number_ends, sms_text, sms_status, turns)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (call_sid) do nothing returning id""",
        (r["call_sid"], r["patient"], r["call_type"], r["channel"], r["language"], r["started_at"], r["seconds"],
         o["status"], o["next_action"], o["concerns"], o["health_worker_flags"], r["early_hang_up"],
         r["interruptions"], r["number_ends"], r["sms_text"], r["sms_status"], Jsonb(r["turns"]))).fetchone()
    todo = followup_for(r, now or datetime.now(IST))
    if new and todo:
        add_followup(c, r["call_sid"], r["patient"], r["language"], *todo)


def add_followup(c, call_sid, patient, language, kind, reason, due):
    c.execute("""insert into followups (call_sid, patient, language, kind, reason, due_at)
                 values (%s, %s, %s, %s, %s, %s) on conflict (call_sid, kind) do nothing""",
              (call_sid, patient, language, kind, reason, due))


def mark_missed_on(c, call_sid, now=None):
    """The patient did not come: call again the next day."""
    row = c.execute("""update bookings b set status = 'missed' from calls c
                       where b.call_sid = %s and b.status = 'booked' and c.call_sid = b.call_sid
                       returning b.patient, c.language""", (call_sid,)).fetchone()
    if row:
        add_followup(c, call_sid, row["patient"], row["language"], "noshow", "missed the visit",
                     callback_due("", now or datetime.now(IST)))
    return bool(row)


def mark_missed(call_sid):
    with pool().connection() as c:
        return mark_missed_on(c, call_sid)


def get_followup(followup_id):
    with pool().connection() as c:
        return c.execute("select * from followups where id = %s", (followup_id,)).fetchone()


def finish_followup(followup_id):
    with pool().connection() as c:
        c.execute("update followups set status = 'done' where id = %s", (followup_id,))


# ---------- command line ----------
def self_test():
    """Exercises every table, then rolls everything back."""
    now = datetime(2030, 1, 7, 12, tzinfo=IST)
    slot = datetime(2030, 1, 14, 10, 30)
    record = {"call_sid": "selftest", "patient": "ramesh", "call_type": "first", "channel": "fake",
              "language": "hi", "started_at": now.isoformat(), "seconds": 40.0, "early_hang_up": False,
              "interruptions": 1, "number_ends": None, "sms_text": "जाँच", "sms_status": None, "turns": [{"a": "नमस्ते"}],
              "outcome": {"status": "booked", "next_action": "remind_before_visit", "concerns": ["cost"],
                          "health_worker_flags": [], "callback_time": None}}
    with pool().connection() as c, c.transaction(force_rollback=True):
        assert all(reserve_on(c, f"selftest-{i}", "ramesh", slot) for i in range(SLOT_CAPACITY))
        assert not reserve_on(c, "selftest", "ramesh", slot), "a full slot took another patient"
        assert reserve_on(c, "selftest", "ramesh", slot + timedelta(days=1))
        save_on(c, record, now)
        save_on(c, record, now)     # the same call twice must not duplicate
        row = c.execute("select * from calls where call_sid = 'selftest'").fetchall()
        assert len(row) == 1 and row[0]["turns"][0]["a"] == "नमस्ते"
        assert mark_missed_on(c, "selftest", now) and not mark_missed_on(c, "selftest", now)
        todo = c.execute("select * from followups where call_sid = 'selftest'").fetchall()
        assert [t["kind"] for t in todo] == ["noshow"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    for flag in ("--setup", "--calls", "--followups"):
        ap.add_argument(flag, action="store_true")
    args = ap.parse_args()
    if not enabled():
        print("DATABASE_URL is missing. Put it in .env")
        return
    try:
        if args.setup:
            with pool().connection() as c:
                c.execute(TABLES)
            print("tables ready: calls, bookings, followups")
            self_test()
            print("self-test passed, nothing left behind")
        elif args.calls:
            with pool().connection() as c:
                rows = c.execute("""select id, started_at, channel, patient, language, status, next_action, seconds
                                    from calls order by id desc limit 20""").fetchall()
            for r in rows:
                print(f"{r['id']:>4}  {r['started_at'].astimezone(IST):%d %b %H:%M}  {r['channel']:<8}{r['patient']:<9}"
                      f"{r['language']}  {r['status']:<12}{r['next_action']}  {r['seconds']:.0f} s")
            print(f"{len(rows)} calls")
        elif args.followups:
            with pool().connection() as c:
                rows = c.execute("select * from followups where status = 'due' order by due_at").fetchall()
            for r in rows:
                print(f"{r['id']:>4}  {r['due_at'].astimezone(IST):%d %b %H:%M}  {r['kind']:<8}{r['patient']:<9}{r['reason']}")
            print(f"{len(rows)} due")
        else:
            ap.print_help()
    finally:
        if _pool:
            _pool.close()


if __name__ == "__main__":
    main()
