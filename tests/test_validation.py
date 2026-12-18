import json

import httpx
import pytest
from fastapi import Depends

from app import contracts as view
from app.errors import success
from app.main import authorize, create_app
from app.store import DATA


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(store):
    api = create_app(store)

    @api.post("/probe")
    def probe(actor=Depends(authorize)):
        return success({})

    @api.get("/broken")
    def broken():
        raise RuntimeError("sensitive value")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),
                                 base_url="http://test") as http:
        yield http


VALID = {"caller_id": "P001", "role": "parent", "args": {}}


@pytest.mark.parametrize("body", [
    {}, [], {"role": "teen", "args": {}}, {"caller_id": "P001", "args": {}},
    {"caller_id": "P001", "role": "parent"}, VALID | {"caller_id": 1},
    VALID | {"role": "malicious"}, VALID | {"args": []},
    VALID | {"args": None}, VALID | {"extra": "malicious"}, VALID | {"caller_id": " "}
])
@pytest.mark.anyio
async def test_validation(client, body):
    response = await client.post("/probe", json=body)
    assert response.json() == {"ok": False, "error": {
        "code": "invalid_request", "message": "Invalid request."}}


@pytest.mark.anyio
async def test_http(client):
    assert (await client.post("/probe", json=VALID)).json() == {"ok": True, "data": {}}
    response = await client.post("/probe", content=b'{"malicious":', headers={"Content-Type": "application/json"})
    assert response.json()["error"]["code"] == "invalid_request"
    assert "malicious" not in response.text
    assert (await client.post("/probe", json=VALID | {"role": "teen"})).json() == {
        "ok": False, "error": {"code": "forbidden", "message": "Access denied."}}
    assert (await client.get("/unknown")).json()["error"]["code"] == "not_found"
    assert (await client.get("/health")).json() == {"status": "ok"}


@pytest.mark.anyio
async def test_unexpected_error(client, caplog):
    response = await client.get("/broken")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "invalid_request"
    assert "sensitive value" not in response.text + caplog.text


def test_allowlists(store):
    data = [call["response"]["data"] for call in
            json.loads((DATA / "sample_calls.json").read_text(encoding="utf8"))]
    assert view.student(store.students["ST001"]) == data[0]["students"][0]
    assert view.roadmap(store.roadmaps["ST001"]) == data[1]
    assert view.session(store.sessions["S001"]) == data[2]["sessions"][0]
    assert view.progress(store.progress["L045"]) == data[3]["entries"][0]
    assert view.faq(store.faqs["F004"]) == data[4]["results"][0]
    assert view.task(dict(data[6]["task"], summary="private")) == data[6]["task"]
    assert view.feedback(dict(data[7]["feedback"], text="private")) == data[7]["feedback"]


def test_private_notes(store):
    for key in ("S010", "S012"):
        row = store.sessions[key]
        result = view.session(row)
        assert row["internal_note"] not in json.dumps(result)
        assert result["summary"] == row["summary_for_family"]
        assert "internal_note" not in result
    assert view.session(store.sessions["S011"])["summary"] is None
