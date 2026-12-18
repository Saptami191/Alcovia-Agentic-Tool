import json
from datetime import timedelta

import pytest

from app.store import DATA, Store, instant


def test_inventory(store):
    for file, attr, count in [
        ("students", "students", 15), ("parents", "parents", 15),
        ("coaches", "coaches", 3), ("roadmaps", "roadmaps", 14),
        ("sessions", "sessions", 69), ("progress_logs", "progress", 57),
        ("faqs", "faqs", 24), ("sample_calls", None, 8)
    ]:
        rows = json.loads((DATA / f"{file}.json").read_text(encoding="utf8"))
        assert len(rows) == count
        if attr:
            assert len(getattr(store, attr)) == (68 if attr == "sessions" else count)
    assert store.sessions["S057"]["student_id"] == "ST012"
    assert "ST015" not in store.roadmaps


def test_clock(store):
    assert store.now.isoformat() == "2026-12-21T10:00:00+05:30"
    assert store.now == instant("2026-12-21T04:30:00Z")
    start = instant(store.sessions["S007"]["start"])
    assert start == instant("2026-12-21T11:30:00+05:30")
    assert start - store.now == timedelta(minutes=90)
    with pytest.raises(ValueError):
        instant("2026-12-21T10:00:00")


def test_progress_and_snapshot(store):
    assert store.progress["L010"]["student_id"] == "ST003"
    assert [store.progress[k]["date"] for k in ("L006", "L023", "L042")] == [
        "2026-12-17", "2026-12-07", "2026-11-09"]
    snapshot = store.roadmaps["ST002"]
    assert snapshot["goals"][0]["milestones"][1]["status"] == "done"
    assert snapshot["updated_at"] < store.progress["L057"]["date"]
    assert "pending" in store.progress["L057"]["text"]


def test_isolation(store):
    before = {p: p.read_bytes() for p in DATA.glob("*.json")}
    store.sessions.pop("S057")
    assert "S057" in store.original_sessions and "S057" in Store(journal_path=store.journal_path).sessions
    with pytest.raises(TypeError):
        store.original_sessions["S057"]["status"] = "scheduled"
    assert all(p.read_bytes() == value for p, value in before.items())


@pytest.mark.parametrize("file,change", [
    ("sessions", lambda rows: rows[-1].update(student_id="ST001")),
    ("sessions", lambda rows: rows[0].update(duration_min=-1)),
    ("progress_logs", lambda rows: rows[9].update(logged_by="C01")),
    ("students", lambda rows: rows.append(rows[0])),
])
def test_invalid_source(alter, file, change):
    with pytest.raises(ValueError, match="Invalid or unavailable dataset"):
        Store(alter(file, change))
