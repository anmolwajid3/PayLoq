"""Human spot checks on samples and the results report (work order: evaluation)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.services.report import build_report
from payloq_api.services.review import (
    ReviewError,
    review_payload,
    save_answer_review,
    save_data_review,
)

router = APIRouter(tags=["research"])


class AnswerReviewIn(BaseModel):
    id: str = Field(max_length=400)
    ratings: dict[str, str]
    note: str = Field(default="", max_length=1000)


class DataReviewIn(BaseModel):
    id: str = Field(max_length=400)
    verdict: str
    note: str = Field(default="", max_length=1000)


@router.get("/review")
def get_review(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return review_payload(settings.artifact_dir, settings.repo_root)


@router.post("/review/answer")
def post_answer_review(
    body: AnswerReviewIn,
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        save_answer_review(
            settings.artifact_dir,
            card_id=body.id,
            reviewer=user.username,
            ratings=body.ratings,
            note=body.note,
        )
    except ReviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return review_payload(settings.artifact_dir, settings.repo_root)


@router.post("/review/data")
def post_data_review(
    body: DataReviewIn,
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        save_data_review(
            settings.artifact_dir,
            card_id=body.id,
            reviewer=user.username,
            verdict=body.verdict,
            note=body.note,
        )
    except ReviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return review_payload(settings.artifact_dir, settings.repo_root)


@router.get("/report")
def get_report(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return build_report(settings.artifact_dir)
