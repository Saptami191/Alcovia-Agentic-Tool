import asyncio
import json

import httpx
import pytest

from app import journal
from app.main import create_app
from app.store import Store

pytestmark = pytest.mark.anyio
MOVE = "/tools/reschedule_session"
FEEDBACK = "/tools/log_feedback"
TASK = "/tools/escalate_to_coach"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(store):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(store)),
                                 base_url="http://test") as api:
        yield api


def booking(session="S005", student="ST014", hour=10):
    return MOVE, {"caller_id": student, "role": "teen", "args": {
        "session_id": session, "new_datetime": f"2026-12-28T{hour:02}:00:00+05:30"}}


async def race(client, requests):
    gate = asyncio.Barrier(len(requests))

    async def send(path, body):
        await gate.wait()
        response = await client.post(path, json=body)
        assert response.status_code == 200
        return response.json()

    return await asyncio.gather(*(send(*request) for request in requests))


def verify_replay(store):
    recovered = Store(journal_path=store.journal_path)
    assert recovered.sessions == store.sessions
    assert recovered.events == store.events
    assert tuple(map(json.loads, store.journal_path.read_bytes().splitlines())) == store.events
    return recovered


@pytest.mark.parametrize("other", [booking("S040", "ST007"), booking("S067")])
async def test_competing_bookings(client, store, other):
    results = await race(client, [booking(), other])
    assert sum(result["ok"] for result in results) == 1
    assert len(store.events) == 1
    verify_replay(store)


async def test_concurrent_quota(client, store):
    results = await race(client, [booking(hour=h) for h in range(8, 16)])
    assert sum(result["ok"] for result in results) == 3
    assert len(store.events) == 3
    recovered = verify_replay(store)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(recovered)),
                                 base_url="http://test") as restarted:
        response = await restarted.post(MOVE, json=booking(hour=16)[1])
        assert response.json()["error"]["code"] == "invalid_request"


async def test_concurrent_records(client, store):
    requests = []
    for i in range(8):
        for url, args in [(TASK, {"reason": "help", "summary": str(i)}), (FEEDBACK, {"text": str(i)})]:
            requests.append((url, {"caller_id": "P014", "role": "parent",
                                   "args": {"student_id": "ST014", **args}}))
    results = await race(client, requests)
    refs = set()
    for result in results:
        key, data = next(iter(result["data"].items()))
        refs.add(data[key + "_id"])
    assert len(refs) == len(store.events) == len(requests)
    assert len({e["action_id"] for e in store.events}) == len(requests)
    verify_replay(store)


async def test_reset_race(client, store):
    await client.post(MOVE, json=booking(hour=9)[1])
    results = await race(client, [booking(hour=12), ("/reset", None)])
    assert all(item["ok"] for item in results)
    assert len(store.events) <= 1
    if store.events:
        assert store.events[0]["previous_start"] == store.original_sessions["S005"]["start"]
        assert store.sessions["S005"]["start"] == booking(hour=12)[1]["args"]["new_datetime"]
    else:
        assert store.sessions == store.original_sessions
    verify_replay(store)


@pytest.mark.parametrize("operation", ["fsync", "replace"])
async def test_write_failure(client, store, monkeypatch, operation):
    assert (await client.post(MOVE, json=booking()[1])).json()["ok"]
    before = store.journal_path.read_bytes()
    original = dict(store.sessions)

    def fail(*args):
        raise OSError("sensitive failure")

    monkeypatch.setattr(journal.os, operation, fail)
    for path, body in [booking(hour=11), ("/reset", None)]:
        response = await client.post(path, json=body)
        assert response.status_code == 500
        assert response.json()["ok"] is False and "sensitive" not in response.text
        assert store.sessions == original and store.journal_path.read_bytes() == before
        assert len(store.events) == 1
    verify_replay(store)


async def test_short_write_preserves_last_commit(client, store, monkeypatch):
    assert (await client.post(MOVE, json=booking()[1])).json()["ok"]
    original = store.journal_path.read_bytes()
    make_temp = journal.NamedTemporaryFile

    def short_writer(**kwargs):
        tmp = make_temp(**kwargs)
        write = tmp.write
        tmp.write = lambda content: write(content[:-1])
        return tmp

    with monkeypatch.context() as patch:
        patch.setattr(journal, "NamedTemporaryFile", short_writer)
        response = await client.post(MOVE, json=booking(hour=11)[1])
    assert response.status_code == 500 and response.json()["ok"] is False
    assert store.journal_path.read_bytes() == original
    assert not list(store.journal_path.parent.glob(store.journal_path.name + ".*"))
    verify_replay(store)
    assert (await client.post(MOVE, json=booking(hour=11)[1])).json()["ok"]
    assert len(store.events) == 2


async def test_corrupt_recovery(client, store):
    await client.post(MOVE, json=booking()[1])
    path = store.journal_path
    line = path.read_bytes()
    event = json.loads(line)
    for bad in [line[:-1], b"invalid\n", line + line,
                json.dumps(event | {"caller_id": "ST001"}).encode() + b"\n",
                json.dumps(event | {"previous_start": "wrong"}).encode() + b"\n"]:
        path.write_bytes(bad)
        with pytest.raises(ValueError, match="Cannot safely recover"):
            Store(journal_path=path)
        assert path.read_bytes() == bad
