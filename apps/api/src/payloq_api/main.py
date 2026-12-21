"""FastAPI entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from sqlmodel import Session
from fastapi.middleware.cors import CORSMiddleware

from payloq_api.config import Settings, get_settings
from payloq_api.db import get_engine, init_db
from payloq_api.routers import (
    auth,
    company_data,
    jobs,
    research,
    runs,
    scenarios,
    scorecards,
    spotcheck,
)
from payloq_api.schemas import HealthOut
from payloq_api.seed import seed
from payloq_api.services.generate import mark_interrupted_runs
from payloq_api.services.judge_toggle import reset_judge_toggle
from payloq_api.services.race import reconcile_stale_race


def on_startup() -> None:
    """Process start: judging is off, and a leftover race is not still running."""
    settings = get_settings()
    settings.artifact_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    seed()
    reset_judge_toggle()
    reconcile_stale_race(settings.artifact_dir)
    with Session(get_engine()) as session:
        mark_interrupted_runs(session)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    on_startup()
    yield


def _refuse_unsafe_hosted_config() -> None:
    problems = get_settings().deploy_problems()
    if problems:
        raise RuntimeError("Not starting as a hosted deployment: " + " ".join(problems))


_refuse_unsafe_hosted_config()

app = FastAPI(
    title="Liquidity Lab API",
    description=(
        "Research PoC — browse scenarios, generate packs, chat demo over figures, "
        "synthetic financial packs."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(scenarios.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(company_data.router, prefix="/api")
app.include_router(scorecards.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(spotcheck.router, prefix="/api")
app.include_router(research.router, prefix="/api")


@app.get("/api/health", response_model=HealthOut)
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthOut:
    db_kind = "sqlite" if settings.is_sqlite else "postgres"
    return HealthOut(
        status="ok",
        database=db_kind,
        artifact_dir=str(settings.artifact_dir),
    )


def run() -> None:
    import uvicorn

    uvicorn.run(
        "payloq_api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    run()
