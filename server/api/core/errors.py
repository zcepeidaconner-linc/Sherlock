"""Unexpected errors answer with an error ID, never with their own text.

An exception nobody expected - a bug, a database that went away, a service that
misbehaved - must not reach the browser as its message: that text can carry
data, file paths and internal names. The browser gets

    500 {"detail": "Something went wrong. Error ID: <id>", "error_id": "<id>"}

and the details go to Sentry and the log under the same ID, so whoever reports
the problem can quote it. Expected errors - a value the user got wrong, a row
that is not there - keep their specific 4xx messages
(tests/api/test_error_text.py holds the line).

A broad `except` raises unexpected(exc) for what it caught, or, when the answer
goes on with a field explaining what is missing, puts describe(exc) in that
field; anything nobody caught reaches the handler install() registers.
"""

from __future__ import annotations

import logging
import uuid

import sentry_sdk
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

log = logging.getLogger("server.errors")


class UnexpectedError(HTTPException):
    """An unexpected failure, already reported, answered with its error ID.

    An HTTPException, so `except HTTPException: raise` blocks pass it through
    instead of reporting it twice. Sentry's own report of this wrapper is
    dropped in observability.scrub_event: unexpected() already reported the
    cause, with its traceback, under this ID."""

    def __init__(self, error_id: str, status_code: int = 500) -> None:
        super().__init__(status_code=status_code, detail=message(error_id))
        self.error_id = error_id


def message(error_id: str) -> str:
    """The one line the browser sees for an unexpected failure."""
    return f"Something went wrong. Error ID: {error_id}"


def report(exc: BaseException) -> str:
    """Send exc to Sentry and the log; return the ID both carry."""
    error_id = (sentry_sdk.capture_exception(exc) or sentry_sdk.last_event_id()
                or uuid.uuid4().hex)
    log.error("unexpected error %s", error_id, exc_info=exc)
    return error_id


def unexpected(exc: BaseException, status_code: int = 500) -> UnexpectedError:
    """What a broad except block raises instead of the exception's text."""
    if isinstance(exc, UnexpectedError):
        return exc
    return UnexpectedError(report(exc), status_code)


def describe(exc: BaseException) -> str:
    """What a broad except block puts in a response field instead of the
    exception's text: the failure is reported, and the field carries its ID."""
    if isinstance(exc, UnexpectedError):
        return exc.detail
    return message(report(exc))


def body(error_id: str) -> dict:
    return {"detail": message(error_id), "error_id": error_id}


def install(app: FastAPI) -> None:
    @app.exception_handler(UnexpectedError)
    async def _reported(request: Request, exc: UnexpectedError) -> JSONResponse:
        return JSONResponse(body(exc.error_id), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _uncaught(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(body(report(exc)), status_code=500)
