"""
Reusable response formatting for the API.

This module knows nothing about MongoDB (or any database): endpoints hand it
plain Python data plus pagination numbers, and it returns the standard JSON
envelope. Swapping MongoDB for PostgreSQL does not require changing this file.

Standard envelope:
    response_code, error_response, data, total_size, size, offset, limit
"""
import logging
from typing import Any, Optional

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("api")


class ApiError(Exception):
    """Raise this anywhere in an endpoint to produce a standardized error."""

    def __init__(self, status_code: int, message: str, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.details = details


def build_response(
    response_code: int,
    data: Any = None,
    error_response: Optional[dict] = None,
    total_size: Optional[int] = None,
    size: Optional[int] = None,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
) -> dict:
    """The one place the envelope's shape is defined."""
    return {
        "response_code": response_code,
        "error_response": error_response,
        "data": data,
        "total_size": total_size,
        "size": size,
        "offset": offset,
        "limit": limit,
    }


def success(
    data: Any,
    *,
    status_code: int = 200,
    total_size: Optional[int] = None,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
) -> JSONResponse:
    """Standard success response.

    * list  -> size is len(data); total_size defaults to len(data) unless the
               endpoint supplies the real (pre-pagination) count.
    * dict  -> a single resource: size and total_size are both 1.
    * None  -> size 0.
    """
    if isinstance(data, (list, tuple)):
        data = list(data)
        size = len(data)
        total = size if total_size is None else total_size
    elif data is None:
        size, total = 0, (0 if total_size is None else total_size)
    else:
        size, total = 1, 1
    body = build_response(
        status_code, data=data, total_size=total, size=size, offset=offset, limit=limit
    )
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


def error(status_code: int, message: str, details: Any = None) -> JSONResponse:
    """Standard error response (data is null, size is 0)."""
    err = {"message": message}
    if details is not None:
        err["details"] = details
    body = build_response(status_code, error_response=err, size=0)
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


# ---- exception handlers (registered in api.py) ------------------------------

async def api_error_handler(request: Request, exc: ApiError):
    return error(exc.status_code, exc.message, exc.details)


async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Unknown routes (404), wrong methods (405), and any HTTPException."""
    response = error(exc.status_code, str(exc.detail))
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


async def validation_error_handler(request: Request, exc: RequestValidationError):
    """FastAPI's 422s (bad query parameters or request bodies), same envelope."""
    problems = [
        {
            "field": ".".join(str(part) for part in e["loc"]),
            "message": e["msg"],
            "type": e["type"],
        }
        for e in exc.errors()
    ]
    return error(422, "Request validation failed", {"errors": problems})


async def unexpected_error_handler(request: Request, exc: Exception):
    """Last resort: log the real problem, tell the client nothing sensitive."""
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return error(500, "Internal server error")
