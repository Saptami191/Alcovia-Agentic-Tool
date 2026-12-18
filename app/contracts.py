from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    caller_id: str = Field(pattern=r"^\S+$")
    role: Literal["teen", "parent", "coach"]
    args: dict[str, object]


def select(row, *keys):
    return {key: row[key] for key in keys}


def student(row):
    return select(row, "student_id", "name", "grade", "coach_id", "status")


def roadmap(row):
    # Preserve the dated snapshot, including ST002-G1-M2 despite later L057.
    result = select(row, "student_id", "updated_at")
    result["goals"] = [
        dict(select(goal, "goal_id", "title"), milestones=[
            select(m, "milestone_id", "title", "status", "due_date")
            for m in goal["milestones"]
        ])
        for goal in row["goals"]
    ]
    return result


def session(row):
    result = select(row, "session_id", "student_id", "type", "mentor_name",
                    "start", "duration_min", "status")
    result["summary"] = row.get("summary_for_family") or None
    return result


def progress(row):
    return select(row, "log_id", "student_id", "date", "text")


def faq(row):
    return select(row, "faq_id", "question", "answer", "updated_at")


def task(row):
    return select(row, "task_id", "student_id", "coach_id", "reason")


def feedback(row):
    return select(row, "feedback_id", "student_id")
