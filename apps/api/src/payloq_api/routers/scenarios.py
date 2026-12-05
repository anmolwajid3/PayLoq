"""Scenario browse / create."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from payloq_generator.behaviour_text import describe_behaviour
from payloq_schemas.models import GeneratorInput
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from payloq_api.auth import get_current_user
from payloq_api.db import get_session
from payloq_api.models import Scenario, User
from payloq_api.schemas import SEED_MAX, SEED_MIN, ScenarioCreate, ScenarioOut
from payloq_api.services.preset_overrides import OverrideError, apply_overrides, editable_fields
from payloq_api.services.scenario_outcome import scenario_outcome

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


def _behaviour(input_json: dict) -> tuple[str, str, str]:
    """Profile and FI/EN text from the generator. Empty when input_json is not a pack input."""
    try:
        text = describe_behaviour(GeneratorInput.model_validate(input_json))
    except Exception:
        # A bad custom row still lists. The stored blurb stays as the UI fallback.
        return "", "", ""
    return text["profile"], text["description_fi"], text["description_en"]


def _out(s: Scenario) -> ScenarioOut:
    profile, behaviour_fi, behaviour_en = _behaviour(s.input_json or {})
    return ScenarioOut(
        id=s.id or 0,
        slug=s.slug,
        title_fi=s.title_fi,
        title_en=s.title_en,
        description_fi=s.description_fi,
        description_en=s.description_en,
        behaviour_profile=profile,
        behaviour_fi=behaviour_fi,
        behaviour_en=behaviour_en,
        is_preset=s.is_preset,
        input_json=s.input_json,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


@router.get("", response_model=list[ScenarioOut])
def list_scenarios(
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[ScenarioOut]:
    rows = session.exec(select(Scenario).order_by(Scenario.is_preset.desc(), Scenario.slug)).all()
    return [_out(r) for r in rows]


@router.get("/{slug}", response_model=ScenarioOut)
def get_scenario(
    slug: str,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ScenarioOut:
    row = session.exec(select(Scenario).where(Scenario.slug == slug)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return _out(row)


@router.get("/{slug}/outcome")
def get_scenario_outcome(
    slug: str,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    seed: int = 42,
) -> dict[str, Any]:
    """How the scenario behaves: the generator's output for its parameters, not saved."""
    row = session.exec(select(Scenario).where(Scenario.slug == slug)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    try:
        out = scenario_outcome(row.input_json or {}, seed=seed)
    except Exception as exc:  # a custom row may hold parameters that cannot run
        raise HTTPException(status_code=422, detail=f"Scenario cannot be generated: {exc}") from exc
    return {**out, "editable_fields": _editable(row.input_json or {})}


class OutcomePreview(BaseModel):
    seed: int = Field(default=42, ge=SEED_MIN, le=SEED_MAX)
    overrides: dict[str, Any] = Field(default_factory=dict)
    scale_money_to_size: bool = False


@router.post("/{slug}/outcome")
def preview_scenario_outcome(
    slug: str,
    body: OutcomePreview,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    """How the scenario behaves with the user's changes, before anything is generated."""
    row = session.exec(select(Scenario).where(Scenario.slug == slug)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    try:
        changed, changes = apply_overrides(
            row.input_json or {}, body.overrides, scale_money_to_size=body.scale_money_to_size
        )
    except OverrideError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        out = scenario_outcome(changed, seed=body.seed)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Scenario cannot be generated: {exc}") from exc
    return {**out, "changes": changes, "editable_fields": _editable(changed)}


def _editable(input_json: dict[str, Any]) -> list[dict[str, Any]]:
    """Fields the user may change before generating, with their current values."""
    rows = []
    for path, meta in editable_fields().items():
        section, key = path.split(".", 1)
        rows.append(
            {
                "path": path,
                "format": meta["format"],
                "label_en": meta["label"]["en"],
                "label_fi": meta["label"]["fi"],
                "value": (input_json.get(section) or {}).get(key),
            }
        )
    return rows


@router.post("", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
def create_scenario(
    body: ScenarioCreate,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ScenarioOut:
    existing = session.exec(select(Scenario).where(Scenario.slug == body.slug)).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Slug already exists")
    try:
        GeneratorInput.model_validate(body.input_json)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Invalid input_json: {exc}") from exc

    now = datetime.now(timezone.utc)
    row = Scenario(
        slug=body.slug,
        title_fi=body.title_fi,
        title_en=body.title_en,
        description_fi=body.description_fi,
        description_en=body.description_en,
        is_preset=False,
        input_json=body.input_json,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return _out(row)
