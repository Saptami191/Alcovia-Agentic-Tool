"""Single-process JSONL journal. Call under Store.lock or during startup.

Each line contains action_id, tool, timestamp, caller_id, role, student_id and
private args. Moves add previous_start and new_start. Tasks add task_id and
coach_id. Feedback adds feedback_id. File order breaks fixed-clock ties.
"""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from .access import Access
from .actions import ACTIONS
from .contracts import ToolRequest
from .errors import DomainError, success
from .store import freeze, unique_keys


def replace(path, content):
    # A same-directory replacement keeps the previous file intact on failure.
    tmp = NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False)
    try:
        with tmp:
            if tmp.write(content) != len(content):
                raise OSError("Incomplete journal write")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    except OSError:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def prepare(store, tool, body, args, action_id):
    change = tool(Access(store, body), args, action_id)
    event = {
        "action_id": action_id, "tool": tool.__name__, "timestamp": store.now.isoformat(),
        "caller_id": body.caller_id, "role": body.role, "student_id": change.student_id,
        "args": args.model_dump(), **change.details,
    }
    sessions = store.sessions
    if change.session:
        sessions = dict(sessions)
        sessions[args.session_id] = freeze(change.session)
    return event, sessions, success(change.data)


def commit(store, tool, body):
    event, sessions, response = prepare(store, tool, body, body.args, uuid4().hex)
    # Serialize before any durable change, including user-supplied Unicode.
    json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf8")
    line = (json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n").encode("utf8")
    events = store.events + (event,)
    path = store.journal_path
    existing = path.read_bytes() if path.exists() else b""
    if existing != store.journal_bytes:
        raise OSError("Journal changed outside this process")
    content = existing + line
    replace(path, content)
    store.sessions, store.events, store.journal_bytes = sessions, events, content
    return response


def reset(store):
    sessions = dict(store.original_sessions)
    replace(store.journal_path, b"")
    store.sessions, store.events, store.journal_bytes = sessions, (), b""
    return success({})


def recover(store):
    # Re-run the same authorization and policy checks, without writing or generating IDs.
    path = store.journal_path
    if not path.exists():
        return
    tools = {tool.__name__: tool for tool in ACTIONS}
    ids = set()
    try:
        content = path.read_bytes()
        if content and not content.endswith(b"\n"):
            raise ValueError
        for line in content.splitlines():
            event = json.loads(line.decode("utf8"), object_pairs_hook=unique_keys)
            uid = event["action_id"]
            if UUID(uid).hex != uid or uid in ids:
                raise ValueError
            ids.add(uid)
            tool = tools[event["tool"]]
            body = ToolRequest(**{k: event[k] for k in ("caller_id", "role", "args")})
            args = tool.__annotations__["args"].model_validate(body.args)
            expected, sessions, _ = prepare(store, tool, body, args, uid)
            if expected != event:
                raise ValueError
            store.sessions = sessions
            store.events += (event,)
        store.journal_bytes = content
    except (DomainError, KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError):
        raise ValueError("Cannot safely recover action journal") from None
