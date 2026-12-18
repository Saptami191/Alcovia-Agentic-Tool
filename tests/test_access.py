import pytest

from app.access import Access
from app.contracts import ToolRequest
from app.errors import Code, DomainError
from app.store import Store


def access(store, caller, role):
    return Access(store, ToolRequest(caller_id=caller, role=role, args={}))


@pytest.mark.parametrize("caller,role,ids", [
    ("ST005", "teen", {"ST005"}), ("P004", "parent", {"ST005", "ST006"}),
    ("P006", "parent", {"ST008"}), ("P007", "parent", {"ST008"}),
    ("C01", "coach", {"ST001", "ST002", "ST005", "ST008", "ST012"}),
])
def test_scope(store, caller, role, ids):
    actor = access(store, caller, role)
    assert actor.student_ids == ids
    for sid in ids:
        assert actor.student(sid)["student_id"] == sid
    assert len(actor.visible_faqs()) == 22
    assert all(row["audience"] == "all" for row in actor.visible_faqs())


@pytest.mark.parametrize("caller,role", [
    ("P999", "parent"), ("P004", "coach"), ("st003", "teen"), ("C01", "teen")
])
def test_invalid_identity(store, caller, role):
    with pytest.raises(DomainError) as error:
        access(store, caller, role)
    assert error.value.code == Code.FORBIDDEN


@pytest.mark.parametrize("caller,role,sid", [
    ("ST005", "teen", "ST006"), ("P007", "parent", "ST012"), ("C01", "coach", "ST006")
])
def test_indistinguishable(store, caller, role, sid):
    actor = access(store, caller, role)
    for check, key in [(actor.student, sid), (actor.student, "ST999"),
                       (actor.session, "S005"), (actor.session, "S999"),
                       (actor.coach_for, sid)]:
        with pytest.raises(DomainError) as error:
            check(key)
        assert error.value.code == Code.FORBIDDEN
        assert str(error.value) == "Access denied."


def test_verified_ownership(store):
    actor = access(store, "P014", "parent")
    assert actor.session("S005")["student_id"] == "ST014"
    assert actor.coach_for("ST014") == "C02"


@pytest.mark.parametrize("file,change,caller,role", [
    ("students", lambda rows: rows[0].update(parent_ids=[]), "P001", "parent"),
    ("parents", lambda rows: rows[0].update(student_ids=[]), "P001", "parent"),
    ("coaches", lambda rows: rows[1]["student_ids"].append("ST015"), "C02", "coach"),
    ("coaches", lambda rows: rows[2]["student_ids"].remove("ST015"), "C03", "coach"),
])
def test_one_sided(alter, file, change, caller, role):
    store = Store(alter(file, change))
    with pytest.raises(DomainError):
        access(store, caller, role).student("ST001" if role == "parent" else "ST015")
