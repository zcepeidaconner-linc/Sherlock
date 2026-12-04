"""The export, in one transaction as the member: read the notes their rules
allow, write the CSV, record the export. A failure anywhere records nothing.

A feature's routes reach the database only through its service
(pyproject.toml's import-linter contracts hold that line).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from server.data import db
from server.data import notes as notes_data
from server.domain import notes as notes_domain


def export_csv(claims: Mapping[str, Any]) -> str:
    with db.as_user(claims) as conn:
        rows = notes_data.for_export(conn)
        text = notes_domain.to_csv(rows)
        notes_data.record_export(conn, len(rows))
    return text
