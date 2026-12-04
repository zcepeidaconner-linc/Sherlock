"""The CSV the export writes (server/domain/notes.py)."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import pytest

from server.domain.notes import COLUMNS, neutralize, to_csv

NOTE = {"id": 7, "title": "Plan", "body": "line one\nline two, with \"quotes\"",
        "created_by": "00000000-0000-0000-0000-0000000000a1",
        "created_at": datetime(2026, 10, 14, 9, 30, tzinfo=UTC),
        "updated_at": datetime(2026, 10, 14, 9, 45, tzinfo=UTC)}


def rows(text: str) -> list[list[str]]:
    assert text.startswith("﻿")
    return list(csv.reader(io.StringIO(text[1:])))


@pytest.mark.parametrize("cell", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx",
                                  '=HYPERLINK("http://example.invalid","click")'])
def test_a_cell_a_spreadsheet_would_run_is_written_as_text(cell):
    assert neutralize(cell) == "'" + cell


@pytest.mark.parametrize("cell", ["Plan", "a = b", "1+1", " =x", "", "'already"])
def test_any_other_cell_is_written_as_it_is(cell):
    assert neutralize(cell) == cell


def test_dates_and_missing_values():
    assert neutralize(datetime(2026, 10, 14, 9, 30, tzinfo=UTC)) == "2026-10-14T09:30:00+00:00"
    assert neutralize(None) == ""
    assert neutralize(7) == "7"


def test_the_file_has_a_header_then_a_row_per_note_in_order():
    second = {**NOTE, "id": 8, "title": "=cmd|' /C calc'!A0"}
    table = rows(to_csv([NOTE, second]))
    assert table[0] == list(COLUMNS)
    assert table[1] == ["7", "Plan", 'line one\nline two, with "quotes"',
                        "00000000-0000-0000-0000-0000000000a1",
                        "2026-10-14T09:30:00+00:00", "2026-10-14T09:45:00+00:00"]
    assert table[2][:2] == ["8", "'=cmd|' /C calc'!A0"]


def test_no_notes_is_a_header_alone():
    assert rows(to_csv([])) == [list(COLUMNS)]


def test_rows_end_as_spreadsheets_expect():
    assert to_csv([]).endswith("updated_at\r\n")
