from .contracts import ToolRequest
from .errors import Code, DomainError


def _assigned_coach(store, student_id):
    student = store.students.get(student_id)
    owners = [cid for cid, coach in store.coaches.items()
              if student_id in coach["student_ids"]]
    if not student or owners != [student["coach_id"]]:
        return None
    return owners[0]


class Access:
    def __init__(self, store, request: ToolRequest):
        self.store = store
        identity = request.caller_id
        registry = {"teen": store.students, "parent": store.parents,
                    "coach": store.coaches}[request.role]
        caller = registry.get(identity)
        if caller is None:
            raise DomainError(Code.FORBIDDEN)

        if request.role == "teen":
            allowed = {identity}
        elif request.role == "parent":
            allowed = {sid for sid in caller["student_ids"]
                       if sid in store.students and
                       identity in store.students[sid]["parent_ids"]}
        else:
            allowed = {sid for sid in caller["student_ids"]
                       if _assigned_coach(store, sid) == identity}
        self.student_ids = frozenset(allowed)

    def student(self, sid):
        if sid not in self.student_ids:
            raise DomainError(Code.FORBIDDEN)
        return self.store.students[sid]

    def session(self, session_id):
        row = self.store.sessions.get(session_id)
        if row is None:
            raise DomainError(Code.FORBIDDEN)
        self.student(row["student_id"])
        return row

    def coach_for(self, sid):
        self.student(sid)
        coach = _assigned_coach(self.store, sid)
        if coach is None:
            raise DomainError(Code.FORBIDDEN)
        return coach

    def visible_faqs(self):
        # Neither internal entry explicitly authorizes a caller role.
        return tuple(row for row in self.store.faqs.values()
                     if row["audience"] == "all" and row["category"] != "internal")
