import json
from typing import Literal

from fastapi import Body, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, create_model
from starlette.exceptions import HTTPException

from . import journal
from .access import Access
from .actions import ACTIONS
from .contracts import ToolRequest
from .errors import Code, DomainError, failure, success
from .reads import get_progress, get_roadmap, list_sessions, list_students, search_faqs
from .store import DATA, Store, unique_keys

tools = (list_students, get_roadmap, list_sessions, get_progress, search_faqs, *ACTIONS)


class ToolBodyGuard:
    """Check the wire representation before FastAPI discards duplicate keys."""

    def __init__(self, app):
        self.app = app
        self.paths = {"/tools/" + tool.__name__ for tool in tools} | {"/reset"}

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in self.paths):
            return await self.app(scope, receive, send)
        body = bytearray()
        async for chunk in Request(scope, receive).stream():
            if len(body) + len(chunk) > 65536:
                return await failure(Code.INVALID, 413)(scope, receive, send)
            body.extend(chunk)
        try:
            if scope["path"] == "/reset":
                if body and json.loads(body.decode("utf8"), object_pairs_hook=unique_keys) != {}:
                    return await failure(Code.INVALID)(scope, receive, send)
            else:
                json.loads(body.decode("utf8"), object_pairs_hook=unique_keys)
        except (ValueError, RecursionError):
            return await failure(Code.INVALID)(scope, receive, send)

        async def replay():
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


class ServiceInfo(BaseModel):
    service: str
    docs: str
    synthetic_data_only: bool


class Health(BaseModel):
    status: Literal["ok"]


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict[str, object]


class Result(BaseModel):
    ok: Literal[True]
    data: dict


class ErrorDetail(BaseModel):
    code: Code
    message: str


class Failure(BaseModel):
    ok: Literal[False]
    error: ErrorDetail


def register(api, tool, example):
    name = tool.__name__
    args = tool.__annotations__["args"]
    envelope = create_model(name + "_request", __base__=ToolRequest, args=(args, ...))

    def execute(body: envelope = Body(openapi_examples={"sample": {"value": example}}),
                store: Store = Depends(get_store)):
        with store.lock:
            if tool in ACTIONS:
                return journal.commit(store, tool, body)
            return success(tool(Access(store, body), body.args))

    description = " ".join(tool.__doc__.split())
    api.post("/tools/" + name, name=name, description=description,
             response_model=Result | Failure, responses={
        200: {"description": "Success {ok:true,data:{...}} or {ok:false,error:{code,message}}. "
                             "Codes: forbidden, invalid_request, not_found, needs_clarification."},
        "4XX": {"model": Failure, "description": "HTTP error using the same failure envelope."},
        500: {"model": Failure, "description": "Unexpected service failure."},
    })(execute)
    return {"name": name, "description": description, "parameters": args.model_json_schema()}


def get_store(request: Request) -> Store:
    return request.app.state.store


def authorize(body: ToolRequest, store: Store = Depends(get_store)) -> Access:
    return Access(store, body)


def create_app(store=None):
    api = FastAPI(title="Alcovia Agentic Tool", version="0.4.0",
                  description="Synthetic demo only. Caller identity is supplied by the app. "
                              "All callers share bookings, local actions and reset. Use fictional text.")
    api.state.store = store if store is not None else Store()
    api.add_middleware(ToolBodyGuard)
    samples = json.loads((DATA / "sample_calls.json").read_text(encoding="utf8"))
    examples = {item["tool"]: item["request"] for item in samples}
    catalog = [register(api, tool, examples[tool.__name__]) for tool in tools]

    @api.get("/tools", response_model=list[ToolDefinition])
    def discover():
        return catalog

    @api.post("/reset", response_model=Result, responses={500: {"model": Failure}})
    def reset(store: Store = Depends(get_store)):
        """Restore all shared demo bookings and clear the action log and quotas for everyone."""
        with store.lock:
            return journal.reset(store)

    @api.exception_handler(DomainError)
    async def domain_error(request, exc):
        return failure(exc.code, message=exc.public_message)

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return failure(Code.INVALID)

    @api.exception_handler(HTTPException)
    async def http_error(request, exc):
        return failure(Code.MISSING if exc.status_code == 404 else Code.INVALID, exc.status_code)

    @api.middleware("http")
    async def prevent_exception_leaks(request, call_next):
        # Catch before the server can log a traceback containing source values.
        try:
            return await call_next(request)
        except Exception:
            return failure(Code.INVALID, 500)

    @api.get("/", response_model=ServiceInfo)
    def root():
        return {"service": api.title, "docs": "/docs", "synthetic_data_only": True}

    @api.get("/health", response_model=Health)
    def health():
        return {"status": "ok"}

    return api


app = create_app()
