"""Running model jobs, and the Stop button."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from payloq_api.auth import get_current_user
from payloq_api.models import User
from payloq_api.services.model_jobs import list_jobs, request_stop

router = APIRouter()


@router.get("/jobs")
def get_jobs(_: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    return {"jobs": list_jobs()}


@router.post("/jobs/{job_id}/stop")
def post_stop(job_id: str, _: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    if not request_stop(job_id):
        raise HTTPException(status_code=404, detail="No running job with that id can be stopped.")
    return {"stop_requested": True}
