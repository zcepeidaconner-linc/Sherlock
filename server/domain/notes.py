"""Notes as a CSV file (spec section 5). Pure: no I/O, no database.

A spreadsheet runs a cell that starts with =, +, -, @, a tab or a carriage
return as a formula, so a note titled =HYPERLINK(...) would act when someone
opens the export. Such a cell is written with a leading apostrophe, which
spreadsheets show as text and never run.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from datetime import datetime

COLUMNS = ("id", "title", "body", "created_by", "created_at", "updated_at")
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def neutralize(value: object) -> str:
    """The cell's text, made safe to open in a spreadsheet."""
    if value is None:
        text = ""
    elif isinstance(value, datetime):
        text = value.isoformat()
    else:
        text = str(value)
    return "'" + text if text.startswith(_FORMULA_STARTS) else text


def to_csv(notes: Iterable[Mapping[str, object]]) -> str:
    """A header row, then one row per note in the order given. It starts with
    a byte-order mark, so Excel reads accented text as UTF-8."""
    out = io.StringIO()
    out.write("﻿")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for note in notes:
        writer.writerow([neutralize(note[column]) for column in COLUMNS])
    return out.getvalue()
