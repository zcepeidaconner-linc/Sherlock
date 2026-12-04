"""GET /api/notes/export: every note the member may read, as a CSV download."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request, Response

from ..core.login import claims_of
from . import service

router = APIRouter(prefix="/api/notes", tags=["notes"])


@router.get("/export", response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "The notes, as CSV."}})
def export_notes(request: Request) -> Response:
    text = service.export_csv(claims_of(request))
    return Response(content=text, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="notes-{date.today().isoformat()}.csv"',
        # The file holds every note: never kept by a cache along the way.
        "Cache-Control": "no-store",
    })
