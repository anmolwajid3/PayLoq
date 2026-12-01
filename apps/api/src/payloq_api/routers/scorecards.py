"""Scorecards API. Any signed-in user can read, start a race, or toggle judging."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.schemas import JudgeToggleIn, JudgeToggleOut, RaceJobOut, RaceStartIn, ScorecardOut
from payloq_api.services.judge_toggle import set_live_judging
from payloq_api.services.race import RaceBusy, job_snapshot, start_race
from payloq_api.services.scorecards import scorecard_payload

router = APIRouter(tags=["scorecards"])


@router.get("/scorecards", response_model=ScorecardOut)
def get_scorecards(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return scorecard_payload(settings.artifact_dir)


@router.get("/scorecards/race", response_model=RaceJobOut)
def get_race(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return job_snapshot(settings.artifact_dir)


@router.post("/scorecards/race", response_model=RaceJobOut, status_code=202)
def post_race(
    body: RaceStartIn,
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        return start_race(
            settings.artifact_dir,
            repo_root=settings.repo_root,
            host=settings.ollama_host,
            username=user.username,
            include_optional=body.include_optional,
        )
    except RaceBusy as exc:
        raise HTTPException(status_code=409, detail="A comparison is already running.") from exc


@router.post("/scorecards/judge", response_model=JudgeToggleOut)
def post_judge_toggle(
    body: JudgeToggleIn,
    user: Annotated[User, Depends(get_current_user)],
    _: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return set_live_judging(body.enabled, username=user.username)
