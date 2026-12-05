"""Scorecards API. Any signed-in user can read, start a race, or toggle judging."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from payloq_benchmark.costs import CostSettingsError
from payloq_benchmark.costs import save_settings as save_cost_settings

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.schemas import (
    CostSettingsIn,
    JudgeConfigIn,
    JudgeConfigOut,
    JudgeToggleIn,
    JudgeToggleOut,
    RaceJobOut,
    RaceStartIn,
    ScorecardOut,
)
from payloq_api.services.judge_config import JudgeConfigError, public_judge, save_config
from payloq_api.services.judge_toggle import set_live_judging
from payloq_api.services.race import RaceBusy, job_snapshot, probe_fingpt_pull, start_race
from payloq_api.services.scorecards import scorecard_payload
from payloq_api.services.spotcheck import review_snapshot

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
            models=body.models,
            depth=body.depth,
            languages=body.languages,
            reference=body.reference,
        )
    except RaceBusy as exc:
        raise HTTPException(status_code=409, detail="A comparison is already running.") from exc


@router.post("/scorecards/judge-config", response_model=JudgeConfigOut)
def post_judge_config(
    body: JudgeConfigIn,
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    try:
        saved = save_config(
            settings.artifact_dir,
            wire_model=body.wire_model,
            prompt=body.prompt,
            reset_prompt=body.reset_prompt,
            include_preferences=body.include_preferences,
            prompt_set="prompt" in body.model_fields_set or body.reset_prompt,
        )
    except JudgeConfigError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    review = review_snapshot(settings.artifact_dir)
    judge = public_judge(settings.artifact_dir, [item["text"] for item in review["preferences"]])
    _ = saved
    return {
        "wire_model": judge["judge_wire"],
        "name": judge["judge_name"],
        "label": judge["judge_label"],
        "prompt": judge["judge_prompt"],
        "prompt_custom": judge["judge_prompt_custom"],
        "include_preferences": judge["include_preferences"],
        "catalog": judge["judge_catalog"],
    }


@router.post("/scorecards/cost-settings", response_model=ScorecardOut)
def post_cost_settings(
    body: CostSettingsIn,
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Save cost inputs and return the board with costs worked out again."""
    try:
        save_cost_settings(settings.artifact_dir, body.model_dump(exclude_none=True))
    except CostSettingsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return scorecard_payload(settings.artifact_dir)


@router.get("/scorecards/installed-models")
def get_installed_models(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Every model installed on the model server, grouped by size and purpose."""
    from payloq_api.services.model_choice import installed_models

    return installed_models(settings.ollama_host)


@router.get("/scorecards/lineup")
def get_lineup(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """The three models a new run compares, the judge, and why each was chosen."""
    from payloq_api.services.model_compare import JUDGE_NAME, resolve_compare_lineup
    from payloq_api.services.scorecards import load_rows

    rows, _error = load_rows(settings.artifact_dir)
    lineup = resolve_compare_lineup(host=settings.ollama_host, board_rows=rows)
    return {"lineup": lineup, "judge": JUDGE_NAME, "server_reachable": bool(lineup)}


@router.post("/scorecards/fingpt-probe", response_model=ScorecardOut)
def post_fingpt_probe(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Check the Mac Ollama pull for FinGPT and refresh the board warning."""
    probe_fingpt_pull(settings.artifact_dir, host=settings.ollama_host)
    return scorecard_payload(settings.artifact_dir)


@router.get("/scorecards/judge-status")
def get_judge_status(
    _: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    """Whether the judge can run: the switch and whether a key is set (never the key)."""
    import os

    from payloq_api.services.judge_toggle import product_judge_enabled

    return {
        "switch_on": product_judge_enabled(),
        "key_set": bool(os.environ.get("OPENROUTER_API_KEY", "").strip()),
    }


@router.post("/scorecards/judge", response_model=JudgeToggleOut)
def post_judge_toggle(
    body: JudgeToggleIn,
    user: Annotated[User, Depends(get_current_user)],
    _: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return set_live_judging(body.enabled, username=user.username)
