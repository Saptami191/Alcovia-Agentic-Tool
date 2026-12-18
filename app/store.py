import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from types import MappingProxyType

DATA = Path(__file__).resolve().parents[1] / "data"


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(map(freeze, value))
    return value


def require(condition):
    if not condition:
        raise ValueError("Invalid dataset")


def instant(value):
    result = datetime.fromisoformat(value)
    require(result.utcoffset() is not None)
    return result


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def index(rows, key, pattern, fields):
    require(isinstance(rows, list))
    result = {}
    for row in rows:
        for field in fields.split():
            require(isinstance(row[field], str) and row[field].strip())
        uid = row[key]
        require(re.fullmatch(pattern, uid))
        if uid in result:
            require(key == "session_id" and result[uid] == row)
        else:
            result[uid] = row
    return result


class Store:
    def __init__(self, directory=DATA, *, journal_path=None):
        self.lock = Lock()
        self.journal_path = Path(journal_path or Path(directory).parent / "actions_log.jsonl").resolve()
        self.events = ()
        self.journal_bytes = b""
        try:
            self._load(Path(directory))
        except (KeyError, ValueError, TypeError, AttributeError, OSError):
            raise ValueError("Invalid or unavailable dataset") from None
        from .journal import recover
        recover(self)

    def _load(self, directory):
        def read(name):
            return json.loads((directory / f"{name}.json").read_text(encoding="utf8"),
                              object_pairs_hook=unique_keys)

        meta = read("meta")
        self.now = instant(meta["now"])
        require(meta["timezone"] == "Asia/Kolkata" and
                self.now.utcoffset() == timedelta(hours=5, minutes=30))

        students = index(read("students"), "student_id", r"ST[0-9]{3}", "name coach_id status")
        parents = index(read("parents"), "parent_id", r"P[0-9]{3}", "name")
        coaches = index(read("coaches"), "coach_id", r"C[0-9]{2}", "name")
        for row in students.values():
            require(type(row["grade"]) is int and row["grade"] > 0)
            require(row["status"] in ("active", "paused") and row["coach_id"] in coaches)
            require(isinstance(row["parent_ids"], list) and set(row["parent_ids"]) <= parents.keys())
            date.fromisoformat(row["joined_on"])
        for row in [*parents.values(), *coaches.values()]:
            require(isinstance(row["student_ids"], list) and set(row["student_ids"]) <= students.keys())
        self.students, self.parents, self.coaches = map(freeze, (students, parents, coaches))

        maps = index(read("roadmaps"), "student_id", r"ST[0-9]{3}", "updated_at")
        for sid, row in maps.items():
            require(sid in students)
            date.fromisoformat(row["updated_at"])
            goals = index(row["goals"], "goal_id", sid + r"-G[0-9]+", "title")
            for gid, goal in goals.items():
                milestones = index(goal["milestones"], "milestone_id", gid + r"-M[0-9]+",
                                   "title status due_date")
                for item in milestones.values():
                    date.fromisoformat(item["due_date"])
                    require(item["status"] in ("done", "in_progress", "not_started"))
        self.roadmaps = freeze(maps)

        sessions = index(read("sessions"), "session_id", r"S[0-9]{3}",
                         "student_id mentor_id mentor_name type start status")
        for row in sessions.values():
            require(row["student_id"] in students)
            instant(row["start"])
            require(type(row["duration_min"]) is int and row["duration_min"] > 0)
            require(row["status"] in ("scheduled", "completed", "cancelled"))
            for field in ("summary_for_family", "internal_note"):
                require(row[field] is None or isinstance(row[field], str))
        self.original_sessions = freeze(sessions)
        self.sessions = dict(self.original_sessions)  # Replace rows on future writes.

        logs = index(read("progress_logs"), "log_id", r"L[0-9]{3}", "student_id logged_by text date")
        for lid, row in logs.items():
            if lid == "L010" and row["student_id"] == "st003":
                require("ST003" in students and row["logged_by"] == "C02")
                row["student_id"] = "ST003"
            sid = row["student_id"]
            require(students[sid]["coach_id"] == row["logged_by"])
            require([k for k, c in coaches.items() if sid in c["student_ids"]] == [row["logged_by"]])
            if lid in {"L006", "L023", "L042"} and "/" in row["date"]:
                row["date"] = datetime.strptime(row["date"], "%d/%m/%Y").date().isoformat()
            require(date.fromisoformat(row["date"]).isoformat() == row["date"])
        self.progress = freeze(logs)

        faqs = index(read("faqs"), "faq_id", r"F[0-9]{3}",
                     "question answer category updated_at audience")
        for row in faqs.values():
            date.fromisoformat(row["updated_at"])
            require(row["audience"] in ("all", "internal"))
        self.faqs = freeze(faqs)
