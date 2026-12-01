"""Scorecards read API. Any signed-in user can open it. Judging stays off."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.schemas import ScorecardOut
from payloq_api.services.scorecards import scorecard_payload

router = APIRouter(tags=["scorecards"])


@router.get("/scorecards", response_model=ScorecardOut)
def get_scorecards(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return scorecard_payload(settings.artifact_dir)
