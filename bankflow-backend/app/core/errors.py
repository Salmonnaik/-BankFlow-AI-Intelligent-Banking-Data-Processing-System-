"""Error responses use the envelope the frontend expects: {"error": {"code", "message", "details"}}."""
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_CODES = {
    400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE", 422: "VALIDATION_ERROR", 429: "RATE_LIMITED",
}


def _envelope(status: int, message: str, code: str | None = None, details=None, headers=None) -> JSONResponse:
    body = {"error": {"code": code or _CODES.get(status, f"HTTP_{status}"), "message": message, "details": details}}
    return JSONResponse(body, status_code=status, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _envelope(exc.status_code, message, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg", "")} for e in exc.errors()]
        message = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:]) or 'request'}: {e['msg']}" for e in errors)
        return _envelope(422, message or "Some submitted values are invalid.", details=errors)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):  # noqa: ARG001 - never leak internals
        return _envelope(500, "The server hit an error. Try again shortly.", code="INTERNAL_ERROR")


def bad_request(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail=message)
