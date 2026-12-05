"""API request / response DTOs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from payloq_schemas.company_size import parse_company_size
from payloq_schemas.constants import MONTHS_MAX, MONTHS_MIN
from payloq_schemas.models import OutputOptions


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    display_name: str


class UserOut(BaseModel):
    username: str
    display_name: str


class ScenarioCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    title_fi: str
    title_en: str
    description_fi: str
    description_en: str
    input_json: dict[str, Any]


class ScenarioOut(BaseModel):
    id: int
    slug: str
    title_fi: str
    title_en: str
    description_fi: str
    description_en: str
    # Derived from the generator profile and field map, not description_fi/en.
    behaviour_profile: str = ""
    behaviour_fi: str = ""
    behaviour_en: str = ""
    is_preset: bool
    input_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


# Users pick the seed from a small, easy-to-remember range.
SEED_MIN = 0
SEED_MAX = 100


class GeneratePresetRequest(BaseModel):
    scenario_slug: str
    seed: int = Field(default=42, ge=SEED_MIN, le=SEED_MAX)
    write_xlsx: bool = True
    # Generate → Advanced: amount and format of the data (None keeps the defaults).
    output: Optional[OutputOptions] = None
    language: Literal["fi", "en"] = "fi"
    compare: bool = Field(
        default=False,
        description="Score compare_models on the same preset pack (PL-55). UI should set true.",
    )
    compare_models: Optional[list[str]] = Field(
        default=None,
        description="Ollama tags to compare. Null = size-ladder shortlist. Empty skips.",
    )
    judge: Optional[bool] = Field(
        default=None,
        description=(
            "Let the Claude judge compare the answers for this run (needs OPENROUTER_API_KEY). "
            "Null follows the live-judging switch on the Scorecards page."
        ),
    )
    background: bool = Field(
        default=False,
        description=(
            "When true, return running immediately and finish pack/compare in background. "
            "UI should set true; tests keep false."
        ),
    )
    overrides: Optional[dict[str, Any]] = Field(
        default=None,
        description=(
            "Changes to the preset before it is generated, keyed by the field's place in "
            "input.json (e.g. options.company_size). Empty values keep the preset value."
        ),
    )
    scale_money_to_size: bool = Field(
        default=False,
        description="When company size changes, scale the money figures to the new size.",
    )


class GenerateFromTextRequest(BaseModel):
    text: str = Field(min_length=3)
    llm: Literal["ollama"] = "ollama"
    language: Literal["fi", "en"] = "fi"
    industry: str = "unspecified"
    company_size: str = Field(
        ...,
        description=(
            "Employee count (e.g. 8, 420, or '12 employees') or label "
            "small/medium/large (case-insensitive; FI: pieni/keskikokoinen/suuri)."
        ),
    )
    months: int = Field(default=12, ge=MONTHS_MIN, le=MONTHS_MAX)
    seed: int = Field(default=42, ge=SEED_MIN, le=SEED_MAX)
    write_xlsx: bool = True
    # Generate → Advanced: amount and format of the data (None keeps the defaults).
    output: Optional[OutputOptions] = None
    ollama_model: Optional[str] = None
    ollama_host: Optional[str] = None
    save_as_slug: Optional[str] = Field(
        default=None,
        description="If set, also persist a Scenario row from the generated input.",
    )
    # PL-52: multi-model compare on every NL generate (default shortlist when null).
    compare: bool = Field(
        default=True,
        description="When true, score compare_models on the same pack and attach comparison.",
    )
    compare_models: Optional[list[str]] = Field(
        default=None,
        description=(
            "Ollama tags to compare. Null = size ladder "
            "(llama3.2:1b, 3b, qwen2.5:3b, qwen2.5:7b) + finance when pulled, plus primary. "
            "Empty list skips."
        ),
    )
    judge: Optional[bool] = Field(
        default=None,
        description=(
            "Let the Claude judge compare the answers for this run (needs OPENROUTER_API_KEY). "
            "Null follows the live-judging switch on the Scorecards page."
        ),
    )
    background: bool = Field(
        default=True,
        description=(
            "When true (default), return a running run immediately and finish "
            "Ollama extract / pack / compare in a background task. Poll GET /runs/{id}."
        ),
    )

    @field_validator("company_size")
    @classmethod
    def _normalize_company_size(cls, value: str) -> str:
        return parse_company_size(value)

    @field_validator("months")
    @classmethod
    def _months_range_message(cls, value: int) -> int:
        # Pydantic ge/le already enforces; keep SRS wording for explicit checks.
        if value < 1 or value > 60:
            raise ValueError("Months must be between 1 and 60.")
        return value


class ChatRequest(BaseModel):
    question: Optional[str] = Field(
        default=None,
        description="Free-form FI/EN question. Overrides preset when set.",
    )
    preset: Optional[Literal["cash_drop", "cash_negative"]] = None
    language: Literal["fi", "en"] = "fi"
    # Optional override. Omitted → the benchmark recommendation. Shown when set.
    llm: Optional[Literal["stub", "ollama"]] = None
    ollama_model: Optional[str] = None
    ollama_host: Optional[str] = None
    no_fallback_stub: bool = False


class ChatResponse(BaseModel):
    question: str
    answer: str
    figures: dict[str, Any]
    preset: Optional[str] = None
    llm_adapter: str
    llm_model: Optional[str] = None
    model_source: Optional[str] = None
    recommended_model: Optional[str] = None
    model_override: bool = False
    fallback_note: Optional[str] = None
    metrics: Optional[dict[str, Any]] = None


class ChatPresetOut(BaseModel):
    id: str
    question: str


class ChatSuggestionsRequest(BaseModel):
    language: Literal["fi", "en"] = "fi"
    prior_questions: list[str] = Field(default_factory=list)
    limit: int = Field(default=4, ge=1, le=8)


class OllamaModelOut(BaseModel):
    name: str
    size: Optional[int] = None
    modified_at: Optional[str] = None
    digest: Optional[str] = None
    parameter_size: Optional[str] = None
    family: Optional[str] = None


class OllamaModelsResponse(BaseModel):
    available: bool
    host: str
    models: list[OllamaModelOut] = Field(default_factory=list)
    error: Optional[str] = None
    recommended: list[str] = Field(
        default_factory=list,
        description="Suggested CPU-friendly tags to pull if missing.",
    )
    compare_shortlist: list[str] = Field(
        default_factory=list,
        description="Default PL-52 Generate compare tags (Mac Task B winners).",
    )
    default_model: str | None = Field(
        default=None, description="Configured Ollama model (PAYLOQ_OLLAMA_MODEL)."
    )


class ValidationIssueOut(BaseModel):
    code: str
    message: str
    severity: str


class RunProgressOut(BaseModel):
    percent: int = 0
    stage: str = ""
    label_en: str = ""
    label_fi: str = ""
    done: bool = False
    error: Optional[str] = None


class RunOut(BaseModel):
    id: int
    scenario_id: Optional[int]
    scenario_slug: Optional[str] = None
    source: str
    llm_adapter: str
    llm_model: Optional[str] = None
    llm_fallback_note: Optional[str]
    seed: int
    status: str
    error_message: Optional[str]
    artifact_dir: Optional[str]
    validation_ok: Optional[bool]
    validation_json: Optional[dict[str, Any]]
    pack_summary: Optional[dict[str, Any]]
    from_text: Optional[str]
    created_at: datetime
    artifacts: list[str] = Field(default_factory=list)
    intended_failure: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Set when the scenario is broken on purpose and the checks caught it: "
            "{codes, en, fi}. Such a run has no error_message."
        ),
    )
    comparison: Optional[dict[str, Any]] = Field(
        default=None,
        description="PL-52 multi-model compare payload (from comparison.json when present).",
    )
    progress: Optional[RunProgressOut] = Field(
        default=None,
        description="Live percent/stage from progress.json while status is running.",
    )
    chat_recommended_model: str | None = Field(
        default=None,
        description="Benchmark recommendation the chat answers with (run detail only).",
    )
    chat_default_model: str | None = Field(
        default=None,
        description="Configured model the chat offers as a visible override when no benchmark exists.",
    )


class RunListOut(BaseModel):
    items: list[RunOut]
    total: int
    limit: int
    offset: int
    models: list[str] = Field(default_factory=list)


class HealthOut(BaseModel):
    status: str
    database: str
    artifact_dir: str


class ScorecardModelOut(BaseModel):
    model: str
    status: str | None = None
    composite: float | None = None
    latency_ms: float | None = None
    parameter_score: float | None = None
    reading_score: float | None = None
    mom_score: float | None = None
    interpretation_score: float | None = None
    judge_score: float | None = None
    resource_use: Any = None
    spot_check_status: str | None = None
    agreement: float | None = None
    exclusion_reason: str | None = None
    judge_cap_count: int = 0
    failed_judge_count: int = 0
    flagged_answer_count: int = 0
    tokens_in: int | None = None
    tokens_out: int | None = None
    tokens_total: int | None = None
    runs: int | None = None
    cost: dict[str, Any] | None = None
    language_markers: list[str] = Field(default_factory=list)


class ScorecardWhyOut(BaseModel):
    en: str
    fi: str


class JudgeToggleOut(BaseModel):
    enabled: bool
    updated_by: str | None = None
    updated_at: str | None = None
    resets_on_restart: bool
    armed_by_shell: bool


class ScorecardJudgeOut(BaseModel):
    name: str
    wire_model: str
    provider: str
    live: bool
    label: str | None = None


class JudgeChoiceOut(BaseModel):
    name: str
    label: str
    wire_model: str


class ScenarioBestOut(BaseModel):
    scenario_id: str
    model: str
    composite: float | None = None
    latency_ms: float | None = None


class PreferenceOut(BaseModel):
    text: str


class JudgeConfigIn(BaseModel):
    wire_model: str | None = None
    prompt: str | None = None
    reset_prompt: bool = False
    include_preferences: bool | None = None


class JudgeConfigOut(BaseModel):
    wire_model: str
    name: str
    label: str
    prompt: str
    prompt_custom: bool
    include_preferences: bool
    catalog: list[JudgeChoiceOut]


class RaceEntryOut(BaseModel):
    model: str
    included: bool
    optional: bool
    availability: str
    message: str | None = None
    message_fi: str | None = None


class RaceModelProgress(BaseModel):
    model: str
    state: str


class RaceJobOut(BaseModel):
    status: str
    percent: int
    stage: str
    label_en: str
    label_fi: str
    models_total: int
    models_done: int
    current_model: str | None = None
    started_by: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    judge_enabled: bool
    include_optional: bool
    depth: str = "full"
    languages: str = "scenario"
    reference: bool = False
    judge_note: str | None = None
    models: list[RaceModelProgress] = Field(default_factory=list)


class RaceStartIn(BaseModel):
    include_optional: bool = False
    # Installed models the user ticked. Empty: the default list.
    models: list[str] = Field(default_factory=list, max_length=20)
    # "quick": one seed per scenario (a short test run). "full": every seed.
    depth: str = "full"
    # "scenario": each scenario in its own language. "both": Finnish and English.
    languages: str = "scenario"
    # A cloud model (the judge chosen above) answers too, as a reference; not ranked.
    reference: bool = False


class JudgeToggleIn(BaseModel):
    enabled: bool


class ScorecardOut(BaseModel):
    judge: ScorecardJudgeOut
    judge_toggle: JudgeToggleOut
    agreement_threshold: float
    top_limit: int
    top_count: int
    top: list[ScorecardModelOut]
    why: ScorecardWhyOut
    others: list[ScorecardModelOut]
    provisional: list[ScorecardModelOut] = Field(default_factory=list)
    recommendation_ready: bool = False
    cost_fields_note: str = ""
    fingpt_warning: str | None = None
    fingpt_warning_fi: str | None = None
    race: list[RaceEntryOut]
    fingpt: RaceEntryOut
    store_error: str | None = None
    race_job: RaceJobOut
    ranking_advisory: bool = True
    by_scenario: list[ScenarioBestOut] = Field(default_factory=list)
    judge_catalog: list[JudgeChoiceOut] = Field(default_factory=list)
    judge_prompt: str = ""
    judge_prompt_custom: bool = False
    include_preferences: bool = True
    preferences: list[PreferenceOut] = Field(default_factory=list)
    review_status: str = "not_started"
    cost_settings: dict[str, Any] = Field(default_factory=dict)


class CostSettingsIn(BaseModel):
    """Cost inputs for cost-effectiveness. Fields left out keep their saved values."""

    hardware_price_eur: float | None = None
    hardware_years: float | None = None
    power_watts: float | None = None
    electricity_eur_per_kwh: float | None = None
    upkeep_hours_per_year: float | None = None
    upkeep_eur_per_hour: float | None = None
    runs_per_year: float | None = None
    licence_eur_per_year: dict[str, float] | None = None


class SpotcheckVerdictIn(BaseModel):
    row_id: str
    verdict: Literal["agree", "disagree", "unsure"]
    note: str = ""


class SpotcheckSubmitIn(BaseModel):
    reviewer: str
    verdicts: list[SpotcheckVerdictIn]


class SpotcheckDecisionIn(BaseModel):
    reviewer: str
    model: str
    choice: Literal["withhold", "change_judge"]


class SpotcheckDecisionOut(BaseModel):
    choice: str
    reviewer: str
    date: str
    model: str


class SpotcheckAuditOut(BaseModel):
    reviewer: str
    date: str
    row_id: str
    verdict: str


class SpotcheckFigureOut(BaseModel):
    label_en: str
    label_fi: str
    value: float | None = None


class SpotcheckFailureOut(BaseModel):
    row_id: str
    model: str
    scenario_id: str
    reason: str
    marker: str | None = None


class SpotcheckRowOut(BaseModel):
    row_id: str
    set: str
    review_list: str = "factual"
    model: str
    scenario_id: str
    seed: int
    question_id: str
    question: str
    model_answer: str
    verdict: str | None = None
    note: str | None = None
    judge_verdict: str | None = None
    judge_score: float | None = None
    auto_score: float | None = None
    judge_note: str | None = None
    field_names: list[str] = Field(default_factory=list)
    figures: list[SpotcheckFigureOut] = Field(default_factory=list)
    figures_missing: bool = False


class SpotcheckModelOut(BaseModel):
    model: str
    status: str
    agreement: float | None = None
    decision_pending: bool
    decision: SpotcheckDecisionOut | None = None
    interpretation_reviews: int = 0


class SpotcheckOut(BaseModel):
    submitted: bool
    reviewer: str | None = None
    submitted_at: str | None = None
    random_seed: int
    fixed_seeds: list[int]
    random_per_model: int
    agreement_threshold: float
    min_interpretation_reviews: int = 10
    empty_count: int = 0
    automatic_failures: list[SpotcheckFailureOut] = Field(default_factory=list)
    ready_made_scenarios: list[str]
    judge: ScorecardJudgeOut
    judge_toggle: JudgeToggleOut
    rows: list[SpotcheckRowOut]
    models: list[SpotcheckModelOut]
    audit: list[SpotcheckAuditOut]
    decisions: list[SpotcheckDecisionOut]
    ranking_advisory: bool = True
    review_status: str = "not_started"
    judge_catalog: list[JudgeChoiceOut] = Field(default_factory=list)
    judge_prompt: str = ""
    judge_prompt_custom: bool = False
    include_preferences: bool = True
    preferences: list[PreferenceOut] = Field(default_factory=list)
