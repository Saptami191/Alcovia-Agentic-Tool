from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from . import contracts as view
from .errors import Code, DomainError
from .faq import search
from .store import instant


class Arguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


# Omission yields None internally. Explicit JSON null fails the string schema.
def printable(value):
    if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise ValueError("Unsupported control character")
    return value


Text = Annotated[str, Field(pattern=r"\S"), AfterValidator(printable)]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
                           json_schema_extra={"format": "date"})]


class Students(Arguments):
    name: Text = Field(default_factory=lambda: None)


class Student(Arguments):
    student_id: Text


class Sessions(Student):
    status: Literal["upcoming", "past"] = Field(default_factory=lambda: None)


class Progress(Student):
    start: Day = Field(alias="from", default_factory=lambda: None)
    to: Day = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def calendar_range(self):
        for bound in (self.start, self.to):
            if bound:
                date.fromisoformat(bound)
        if self.start and self.to and self.start > self.to:
            raise ValueError("Reversed interval")
        return self


class Search(Arguments):
    query: Text


def list_students(actor, args: Students):
    """Resolve a student before other calls. Returns self, linked children or assigned
    students including paused students, ordered by ID. Optional name matches part of a
    name ignoring case and spacing. Ask which ID if multiple match. Empty means no
    accessible match. Never guess an ID."""
    needle = " ".join((args.name or "").split()).casefold()
    matches = []
    for sid in sorted(actor.student_ids):
        item = view.student(actor.student(sid))
        item["name"] = " ".join(item["name"].split())
        if needle in item["name"].casefold():
            matches.append(item)
    return {"students": matches}


def get_roadmap(actor, args: Student):
    """Use student_id to read authorized goals and ordered milestones as of updated_at.
    Resolve ambiguous names with list_students first. For current completion consult
    get_progress for later evidence and flag contradictions. A snapshot alone cannot
    confirm current completion. not_found means no recorded roadmap."""
    actor.student(args.student_id)
    row = actor.store.roadmaps.get(args.student_id)
    if row is None:
        raise DomainError(Code.MISSING)
    return view.roadmap(row)


def list_sessions(actor, args: Sessions):
    """Use student_id to find authorized bookings and family summaries, earliest start first.
    Resolve names with list_students. Upcoming means future scheduled, past means
    noncancelled starts at or before the fixed demo clock (2026-12-21 10:00 IST).
    Compare timestamp offsets. Omit status for all records including cancellations.
    Empty means no matching bookings. Confirm apparent policy conflicts with a coach."""
    actor.student(args.student_id)
    rows = []
    for row in actor.store.sessions.values():
        if row["student_id"] != args.student_id:
            continue
        start = instant(row["start"])
        future = start > actor.store.now
        if args.status == "upcoming" and (not future or row["status"] != "scheduled"):
            continue
        if args.status == "past" and (future or row["status"] == "cancelled"):
            continue
        rows.append((start, row["session_id"], view.session(row)))
    return {"sessions": [item for _, _, item in sorted(rows)]}


def get_progress(actor, args: Progress):
    """Use student_id to read authorized progress entries, earliest date first. Resolve
    names with list_students. Optional from and to are inclusive YYYY-MM-DD calendar
    dates in IST. Omit either for an open bound. Empty means no matching evidence.
    Do not infer milestone completion from unrelated entries."""
    actor.student(args.student_id)
    entries = [view.progress(row) for row in actor.store.progress.values()
               if row["student_id"] == args.student_id
               and (not args.start or row["date"] >= args.start)
               and (not args.to or row["date"] <= args.to)]
    entries.sort(key=lambda row: (row["date"], row["log_id"]))
    return {"entries": entries}


def search_faqs(actor, args: Search):
    """Pass one specific programme question as query for the caller's latest visible policy.
    Returns the best supported FAQ with its update date. Ask for a narrower topic on
    needs_clarification. On not_found report no supported answer. Never decide
    individual refund eligibility from a general policy."""
    return {"results": [view.faq(search(actor.visible_faqs(), args.query))]}
