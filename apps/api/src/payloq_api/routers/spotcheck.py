"""Spot-check review API. Signed-in users only. Blind until submit."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.schemas import SpotcheckDecisionIn, SpotcheckOut, SpotcheckSubmitIn
from payloq_api.services.spotcheck import (
    SpotcheckError,
    record_decision,
    spotcheck_payload,
    submit_spotcheck,
)

router = APIRouter(tags=["spotcheck"])


@router.get("/spotcheck", response_model=SpotcheckOut, response_model_exclude_none=True)
def get_spotcheck(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return spotcheck_payload(settings.artifact_dir, settings.repo_root)


@router.post("/spotcheck", response_model=SpotcheckOut, response_model_exclude_none=True)
def post_spotcheck(
    body: SpotcheckSubmitIn,
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        return submit_spotcheck(
            settings.artifact_dir,
            settings.repo_root,
            reviewer=body.reviewer,
            verdicts=[item.model_dump() for item in body.verdicts],
        )
    except SpotcheckError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post(
    "/spotcheck/decisions",
    response_model=SpotcheckOut,
    response_model_exclude_none=True,
)
def post_spotcheck_decision(
    body: SpotcheckDecisionIn,
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        return record_decision(
            settings.artifact_dir,
            settings.repo_root,
            reviewer=body.reviewer,
            model=body.model,
            choice=body.choice,
        )
    except SpotcheckError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
