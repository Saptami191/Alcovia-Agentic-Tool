"""Prepare changes under the store lock. Only the journal publishes them."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import Field, field_validator

from . import contracts as view
from .errors import Code, DomainError
from .reads import Arguments, Student, Text
from .store import instant


class Move(Arguments):
    session_id: Text
    new_datetime: str = Field(
        pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$",
        description="ISO 8601 with explicit offset or Z, e.g. 2026-12-28T17:30:00+05:30",
    )

    @field_validator("new_datetime")
    @classmethod
    def calendar_time(cls, value):
        instant(value)
        return value


class Escalation(Student):
    reason: Text
    summary: Text


class Feedback(Student):
    text: Text


@dataclass
class Change:
    student_id: str
    data: dict
    details: dict
    session: dict | None = None


def check_slot(store, row, start):
    end = start + timedelta(minutes=row["duration_min"])
    # F016 gives one break. Interpret it in the supplied programme year.
    closed = datetime(2026, 12, 30, tzinfo=store.now.tzinfo)
    reopen = datetime(2027, 1, 4, tzinfo=store.now.tzinfo)
    if start < reopen and closed < end:
        raise Unavailable()

    for other in store.sessions.values():
        if other["session_id"] == row["session_id"] or other["status"] == "cancelled":
            continue
        if other["mentor_id"] != row["mentor_id"] and other["student_id"] != row["student_id"]:
            continue
        booked = instant(other["start"])
        if start < booked + timedelta(minutes=other["duration_min"]) and booked < end:
            raise Unavailable()


class Unavailable(DomainError):
    def __init__(self):
        super().__init__(Code.INVALID)
        self.public_message = "That time is unavailable. Choose a different time."


def reschedule_session(actor, args: Move, action_id):
    """Move an active authorized student's future scheduled session. Use list_students
    and list_sessions first. Confirm the exact session_id and new_datetime with the
    user, including timezone offset or Z. Require 12 hours' notice on the existing
    booking, a different future slot and at most three moves per student per IST
    action month. Avoid student and mentor overlaps and the Dec 30 2026 through
    Jan 3 2027 IST break. Updates the local booking and log only. Sends no messages.
    On refusal check the booking and ask for another time rather than retry blindly."""
    row = actor.session(args.session_id)
    sid = row["student_id"]
    store = actor.store
    now = store.now
    old = instant(row["start"])
    if (actor.student(sid)["status"] != "active" or row["status"] != "scheduled"
            or old - now < timedelta(hours=12)):
        raise DomainError(Code.INVALID)

    month = now.isoformat()[:7]
    moves = sum(e["tool"] == "reschedule_session" and e["student_id"] == sid
                and e["timestamp"][:7] == month for e in store.events)
    if moves >= 3:
        raise DomainError(Code.INVALID)
    try:
        start = instant(args.new_datetime).astimezone(now.tzinfo)
        if start <= now or start == old:
            raise DomainError(Code.INVALID)
        check_slot(store, row, start)
    except OverflowError:
        raise DomainError(Code.INVALID) from None
    updated = dict(row, start=start.isoformat())
    return Change(sid, {"session": view.session(updated)},
                  {"previous_start": row["start"], "new_start": updated["start"]}, updated)


def escalate_to_coach(actor, args: Escalation, action_id):
    """Record a local task for an authorized student's verified assigned coach.
    Confirm student_id via list_students and supply a nonblank reason and summary.
    Ask for missing context. Returns a task reference and sends no external messages.
    If routing fails, verify the assignment instead of guessing a destination."""
    coach = actor.coach_for(args.student_id)
    details = {"task_id": "T-" + action_id, "coach_id": coach}
    task = view.task(dict(details, student_id=args.student_id, reason=args.reason))
    return Change(args.student_id, {"task": task}, details)


def log_feedback(actor, args: Feedback, action_id):
    """Record local feedback or a complaint for an authorized student. Confirm
    student_id via list_students and obtain nonblank text. Ask if intent is unclear.
    Returns a feedback reference only. Sends no external messages and creates no
    coach task. Check the student selection on refusal and avoid duplicate submissions."""
    actor.student(args.student_id)
    details = {"feedback_id": "FB-" + action_id}
    feedback = view.feedback(dict(details, student_id=args.student_id))
    return Change(args.student_id, {"feedback": feedback}, details)


ACTIONS = (reschedule_session, escalate_to_coach, log_feedback)
