"""GET /api/jobs/{job_id}: a job's status, progress, and result once it succeeded."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from .queue import get_queue

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}")
def job_status(job_id: str) -> dict:
    job = get_queue().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job.")
    return asdict(job)
