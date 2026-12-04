"""The notes table, as the export reads it (server/api/notes/service.py).

Both run on a connection from db.as_user(), so the table's rules decide what
comes back and the event names the member from their token.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row


def for_export(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Every note the connection's user may read, newest first."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("select id, title, body, created_by, created_at, updated_at "
                    "from api.notes order by created_at desc, id desc")
        return cur.fetchall()


def record_export(conn: psycopg.Connection, count: int) -> None:
    """One notes_exported row in app.audit_log, in the export's transaction."""
    conn.execute("select app.log_event('notes_exported', %s)", (f"{count} notes",))
