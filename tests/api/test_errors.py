"""An unexpected error answers with an error ID, never with its own text;
an expected one keeps its message."""

from __future__ import annotations

import re

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from server.api.core import errors

ID = r"[0-9a-f]{32}"
SECRET = "password=hunter2 host=db.internal"


def _app() -> FastAPI:
    app = FastAPI()
    errors.install(app)

    @app.get("/uncaught")
    def uncaught():
        raise RuntimeError(SECRET)

    @app.get("/caught")
    def caught():
        try:
            raise RuntimeError(SECRET)
        except RuntimeError as exc:
            raise errors.unexpected(exc) from None

    @app.get("/field")
    def field():
        try:
            raise RuntimeError(SECRET)
        except RuntimeError as exc:
            return {"available": False, "reason": errors.describe(exc)}

    @app.get("/expected")
    def expected():
        raise HTTPException(status_code=404, detail="No such note.")

    return app


def test_an_uncaught_error_answers_500_with_an_error_id_only():
    r = TestClient(_app(), raise_server_exceptions=False).get("/uncaught")
    assert r.status_code == 500
    body = r.json()
    assert re.fullmatch(ID, body["error_id"])
    assert body["detail"] == f"Something went wrong. Error ID: {body['error_id']}"
    assert "hunter2" not in r.text


def test_a_caught_error_answers_the_same_way():
    r = TestClient(_app()).get("/caught")
    assert r.status_code == 500
    assert re.fullmatch(rf"Something went wrong\. Error ID: {ID}", r.json()["detail"])
    assert "hunter2" not in r.text


def test_a_response_field_carries_the_error_id_not_the_text():
    r = TestClient(_app()).get("/field")
    assert re.fullmatch(rf"Something went wrong\. Error ID: {ID}", r.json()["reason"])
    assert "hunter2" not in r.text


def test_an_expected_error_keeps_its_message():
    r = TestClient(_app()).get("/expected")
    assert (r.status_code, r.json()) == (404, {"detail": "No such note."})


def test_the_details_go_to_the_log_under_the_same_id(caplog):
    r = TestClient(_app(), raise_server_exceptions=False).get("/uncaught")
    error_id = r.json()["error_id"]
    record = next(rec for rec in caplog.records if error_id in rec.getMessage())
    assert "hunter2" in str(record.exc_info[1])
