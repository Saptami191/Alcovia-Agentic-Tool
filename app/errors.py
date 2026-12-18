from enum import StrEnum

from fastapi.responses import JSONResponse


class Code(StrEnum):
    FORBIDDEN = "forbidden"
    MISSING = "not_found"
    INVALID = "invalid_request"
    CLARIFY = "needs_clarification"


MESSAGES = {
    Code.FORBIDDEN: "Access denied.",
    Code.MISSING: "No result found.",
    Code.INVALID: "Invalid request.",
    Code.CLARIFY: "Please clarify your request.",
}


class DomainError(Exception):
    def __init__(self, code: Code):
        super().__init__(MESSAGES[code])
        self.code = code
        self.public_message = MESSAGES[code]


def failure(code: Code, status=200, message=None):
    return JSONResponse(
        {"ok": False, "error": {"code": code.value, "message": message or MESSAGES[code]}},
        status_code=status,
    )


def success(data: dict):
    return {"ok": True, "data": data}
