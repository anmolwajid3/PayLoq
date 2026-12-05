"""API layer smoke tests (SQLite in-memory / temp file)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

# Configure env before importing the app
_tmp = Path(__file__).resolve().parent / "_api_test_data"
if _tmp.exists():
    shutil.rmtree(_tmp)
_tmp.mkdir(exist_ok=True)
os.environ["PAYLOQ_DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["PAYLOQ_ARTIFACT_DIR"] = str(_tmp / "artifacts")
os.environ["PAYLOQ_JWT_SECRET"] = "test-secret"
os.environ["PAYLOQ_AUTH_USERNAME"] = "payloq"
os.environ["PAYLOQ_AUTH_PASSWORD"] = "payloq"

from payloq_api.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
from payloq_api.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "sqlite"


def test_login_and_scenarios(client: TestClient):
    bad = client.post("/api/auth/login", json={"username": "x", "password": "y"})
    assert bad.status_code == 401

    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "payloq"

    scenarios = client.get("/api/scenarios", headers=headers)
    assert scenarios.status_code == 200
    slugs = {s["slug"] for s in scenarios.json()}
    assert {"good", "weak", "cash_critical"} <= slugs


def test_generate_preset_cash_critical(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "cash_critical", "seed": 42, "write_xlsx": True},
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] == "ok"
    assert body["validation_ok"] is True
    assert body["pack_summary"]["balance_history"]
    assert body["pack_summary"]["projection"]
    assert "input.json" in body["artifacts"]
    assert any(a.endswith(".xlsx") for a in body["artifacts"])

    detail = client.get(f"/api/runs/{body['id']}", headers=headers)
    assert detail.status_code == 200

    art = client.get(
        f"/api/runs/{body['id']}/artifacts/cash_and_invoices.json",
        headers=headers,
    )
    assert art.status_code == 200
    assert "balance_history" in art.json()


def test_llm_models_endpoint(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = client.get("/api/llm/models", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert "available" in body
    assert "models" in body
    assert isinstance(body["models"], list)
    assert "qwen2.5:7b" in body["recommended"]
    # UI must never need stub here — recommended tags are Ollama-only.
    assert all("stub" not in t for t in body["recommended"])
    assert "compare_shortlist" in body
    assert "qwen2.5:3b" in body["compare_shortlist"]
    assert all("stub" not in t for t in body["compare_shortlist"])


def test_generate_from_text_rejects_stub(client: TestClient):
    """From-text is Ollama-only — stub keyword must be rejected at the schema."""
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    run = client.post(
        "/api/generate/from-text",
        headers=headers,
        json={
            "text": "Pieni konepaja, kassa on kriittinen kolmen viikon päästä.",
            "llm": "stub",
            "language": "fi",
            "industry": "machine shop",
            "company_size": "8",
            "months": 12,
            "seed": 42,
        },
    )
    assert run.status_code == 422, run.text
    detail = str(run.json())
    assert "ollama" in detail.lower()


def test_company_data_upload_session_and_logout(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    missing = client.get("/api/company-data/session", headers=headers)
    assert missing.status_code == 404

    files = {
        "files": ("cash.csv", b"week,balance\n1,1200\n2,1100\n", "text/csv"),
    }
    up = client.post("/api/company-data/upload", headers=headers, files=files)
    assert up.status_code == 200, up.text
    body = up.json()
    assert body["filenames"] == ["cash.csv"]
    assert body["ttl_remaining_s"] > 0

    got = client.get("/api/company-data/session", headers=headers)
    assert got.status_code == 200
    assert got.json()["filenames"] == ["cash.csv"]

    # Situation report body must not require `question` (PL-56 bugfix).
    from payloq_api.routers.company_data import CompanyReportRequest

    report_body = CompanyReportRequest(language="en")
    assert report_body.question is None

    bye = client.post("/api/auth/logout", headers=headers)
    assert bye.status_code == 200
    assert bye.json()["cleared_company_data"] is True
    gone = client.get("/api/company-data/session", headers=headers)
    assert gone.status_code == 404


def test_delete_run(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={
            "scenario_slug": "cash_critical",
            "seed": 42,
            "write_xlsx": False,
            "compare": False,
            "background": False,
        },
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["id"]
    deleted = client.delete(f"/api/runs/{run_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    missing = client.get(f"/api/runs/{run_id}", headers=headers)
    assert missing.status_code == 404


def test_generate_from_text_background_returns_running(client: TestClient, monkeypatch):
    """background=true returns immediately with progress; worker is scheduled."""
    called: list[int] = []

    def fake_job(run_id: int, **_kwargs):
        called.append(run_id)

    monkeypatch.setattr(
        "payloq_api.routers.runs.execute_from_text_job", fake_job
    )

    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = client.post(
        "/api/generate/from-text",
        headers=headers,
        json={
            "text": "Monthly revenue 250000 euro. Starting cash 150000.",
            "llm": "ollama",
            "language": "en",
            "industry": "retail",
            "company_size": "12",
            "months": 12,
            "seed": 1,
            "background": True,
            "compare": False,
            "ollama_model": "qwen2.5:7b",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "running"
    assert body["progress"] is not None
    assert body["progress"]["stage"] == "queued"
    assert called == [body["id"]]

    again = client.get(f"/api/runs/{body['id']}", headers=headers)
    assert again.status_code == 200
    assert again.json()["progress"]["percent"] >= 0


def test_generate_from_text_accepts_large_company_size():
    """Request schema normalizes Large → large (generation itself needs Ollama)."""
    from payloq_api.schemas import GenerateFromTextRequest

    body = GenerateFromTextRequest(
        text="Mid-market steel plant; cash is tight within three weeks.",
        llm="ollama",
        language="en",
        industry="steel",
        company_size="Large",
        months=12,
        seed=7,
    )
    assert body.company_size == "large"


def test_generate_from_text_rejects_bad_company_size(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    empty = client.post(
        "/api/generate/from-text",
        headers=headers,
        json={
            "text": "Pieni konepaja.",
            "llm": "ollama",
            "company_size": "  ",
            "months": 12,
        },
    )
    assert empty.status_code == 422

    bad = client.post(
        "/api/generate/from-text",
        headers=headers,
        json={
            "text": "Pieni konepaja.",
            "llm": "ollama",
            "company_size": "huge",
            "months": 12,
        },
    )
    assert bad.status_code == 422
    detail = str(bad.json())
    assert "large" in detail.lower() or "employees" in detail.lower()


def test_chat_uses_run_model_without_llm_body(client: TestClient):
    """UI chat omits llm — endpoint must reuse the run's stored adapter/model."""
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Preset run (no from-text stub). Chat may still use stub override / defaults.
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "cash_critical", "seed": 42, "write_xlsx": False},
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["id"]

    chat = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"preset": "cash_drop", "language": "fi", "llm": "stub"},
    )
    assert chat.status_code == 200, chat.text
    payload = chat.json()
    assert payload["preset"] == "cash_drop"
    assert payload["answer"]
    assert payload["llm_adapter"] in {"stub", "ollama", "ollama->stub"}


def test_chat_demo_on_run(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    presets = client.get("/api/chat/presets?language=fi", headers=headers)
    assert presets.status_code == 200
    ids = {p["id"] for p in presets.json()}
    assert {"cash_drop", "cash_negative"} <= ids

    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "cash_critical", "seed": 42, "write_xlsx": False},
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["id"]

    # Explicit stub override so CI does not call Ollama. The run itself stores a real name.
    chat = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"preset": "cash_negative", "language": "fi", "llm": "stub"},
    )
    assert chat.status_code == 200, chat.text
    payload = chat.json()
    assert payload["preset"] == "cash_negative"
    assert payload["figures"]["first_negative_projection_week"] is not None
    assert payload["figures"]["first_negative_date"] is not None
    assert payload["figures"]["first_negative_balance"] is not None
    assert payload["answer"]
    assert payload["figures"]["first_negative_date"] in payload["answer"]
    assert "when the balance history change is negative" not in payload["answer"].lower()

    drop = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"preset": "cash_drop", "language": "en", "llm": "stub"},
    )
    assert drop.status_code == 200, drop.text
    assert drop.json()["question"] == "Why did cash drop?"

    empty_sugs = client.post(
        f"/api/runs/{run_id}/chat/suggestions",
        headers=headers,
        json={"language": "fi", "prior_questions": []},
    )
    assert empty_sugs.status_code == 200, empty_sugs.text
    empty_ids = [row["id"] for row in empty_sugs.json()]
    assert empty_ids[:2] == ["cash_drop", "cash_negative"]

    refreshed = client.post(
        f"/api/runs/{run_id}/chat/suggestions",
        headers=headers,
        json={
            "language": "en",
            "prior_questions": [
                "Why did cash drop?",
                "When does cash go negative?",
            ],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    refreshed_ids = {row["id"] for row in refreshed.json()}
    assert "cash_drop" not in refreshed_ids
    assert "cash_negative" not in refreshed_ids
    assert refreshed.json(), "expected dynamic follow-ups from run figures"


def test_preset_run_records_a_real_model(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "payloq_api.services.generate.resolve_configured_model",
        lambda settings, host=None: ("ollama", "listed-model"),
    )
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 1, "write_xlsx": False, "compare": False},
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["llm_adapter"] == "ollama"
    assert body["llm_model"] == "listed-model"
    assert body["llm_adapter"] != "none"
    assert body["llm_model"] != "none"


def test_preset_without_a_model_is_an_http_error(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from payloq_llm.answer_model import ModelUnavailable

    def boom(settings, host=None):
        _ = (settings, host)
        raise ModelUnavailable("No model is available.")

    monkeypatch.setattr("payloq_api.services.generate.resolve_configured_model", boom)
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 1, "write_xlsx": False, "compare": False},
    )
    assert run.status_code == 503, run.text
    assert run.json()["detail"] == "No model is available."
    assert '"none"' not in run.text


def test_preset_and_freeform_chat_use_the_same_model(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "weak", "seed": 2, "write_xlsx": False, "compare": False},
    )
    assert run.status_code == 200, run.text
    stored = run.json()
    assert stored["llm_adapter"] == "ollama"
    assert stored["llm_model"]
    assert stored["llm_model"].lower() != "none"
    run_id = stored["id"]
    preset = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"preset": "cash_drop", "language": "en", "llm": "stub"},
    )
    free = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"question": "What is the ending cash?", "language": "en", "llm": "stub"},
    )
    assert preset.status_code == 200, preset.text
    assert free.status_code == 200, free.text
    assert preset.json()["llm_adapter"] == free.json()["llm_adapter"] == "stub"
    assert preset.json()["llm_model"] == free.json()["llm_model"] == "stub"
    assert "cash_end" not in preset.json()["answer"]
    assert "cash_end" not in free.json()["answer"]


def test_chat_without_a_model_is_an_http_error(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from payloq_llm.answer_model import ModelUnavailable

    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 3, "write_xlsx": False, "compare": False},
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["id"]

    def boom(*_args, **_kwargs):
        raise ModelUnavailable("No model is available.")

    monkeypatch.setattr("payloq_api.routers.runs.resolve_run_chat_llm", boom)
    for body in (
        {"preset": "cash_negative", "language": "en"},
        {"question": "What is the ending cash?", "language": "en"},
    ):
        chat = client.post(f"/api/runs/{run_id}/chat", headers=headers, json=body)
        assert chat.status_code == 503, chat.text
        assert chat.json()["detail"] == "No model is available."


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_runs_list_filters_pagination_and_search(client: TestClient):
    """C1: scenario, status, model, date range, seed, plus limit/offset."""
    from datetime import UTC, datetime

    from payloq_api.db import get_engine
    from payloq_api.models import GenerationRun
    from sqlmodel import Session

    headers = _headers(client)
    scenarios = client.get("/api/scenarios", headers=headers).json()
    good_id = next(row["id"] for row in scenarios if row["slug"] == "good")
    weak_id = next(row["id"] for row in scenarios if row["slug"] == "weak")

    def add(**kwargs) -> int:
        with Session(get_engine()) as session:
            row = GenerationRun(**kwargs)
            session.add(row)
            session.commit()
            session.refresh(row)
            assert row.id is not None
            return row.id

    early = add(
        scenario_id=good_id,
        source="preset",
        llm_adapter="ollama",
        llm_model="c1-filter-alpha",
        seed=707,
        status="ok",
        pack_summary={"scenario": "good"},
        created_at=datetime(2026, 3, 2, 8, 0, tzinfo=UTC),
    )
    late = add(
        scenario_id=weak_id,
        source="from_text",
        llm_adapter="ollama",
        llm_model="c1-filter-beta",
        seed=909,
        status="error",
        error_message="c1-needle-zeta",
        from_text="c1-needle-zeta",
        pack_summary={"scenario": "weak"},
        created_at=datetime(2026, 5, 20, 8, 0, tzinfo=UTC),
    )

    matched = client.get(
        "/api/runs",
        headers=headers,
        params={
            "scenario": "weak",
            "status": "error",
            "model": "c1-filter-beta",
            "source": "from_text",
            "seed": 909,
            "date_from": "2026-05-01",
            "date_to": "2026-05-31",
            "q": "c1-needle-zeta",
        },
    )
    assert matched.status_code == 200, matched.text
    body = matched.json()
    ids = [item["id"] for item in body["items"]]
    assert ids == [late]
    assert body["total"] == 1
    assert body["items"][0]["scenario_slug"] == "weak"
    assert "c1-filter-alpha" in body["models"]
    assert "c1-filter-beta" in body["models"]

    march = client.get(
        "/api/runs",
        headers=headers,
        params={
            "date_from": "2026-03-01",
            "date_to": "2026-03-31",
            "seed": 707,
            "model": "c1-filter-alpha",
            "scenario": "good",
        },
    )
    assert march.status_code == 200, march.text
    march_ids = [item["id"] for item in march.json()["items"]]
    assert early in march_ids
    assert late not in march_ids

    page = client.get("/api/runs", headers=headers, params={"limit": 1, "offset": 0})
    assert page.status_code == 200, page.text
    assert len(page.json()["items"]) == 1
    assert page.json()["total"] >= 2
    assert page.json()["limit"] == 1
    assert page.json()["offset"] == 0

    for run_id in (early, late):
        deleted = client.delete(f"/api/runs/{run_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text


def test_scenario_behaviour_comes_from_generator(client: TestClient):
    """C2: list/detail text is describe_behaviour, not the stored blurb."""
    from payloq_generator.behaviour_text import describe_behaviour
    from payloq_generator.engine import _infer_profile
    from payloq_schemas.models import GeneratorInput

    headers = _headers(client)
    rows = client.get("/api/scenarios", headers=headers).json()
    assert rows
    for row in rows:
        if not row["is_preset"]:
            continue
        described = describe_behaviour(GeneratorInput.model_validate(row["input_json"]))
        assert row["behaviour_profile"] == described["profile"] == _infer_profile(
            GeneratorInput.model_validate(row["input_json"])
        )
        assert row["behaviour_en"] == described["description_en"]
        assert row["behaviour_fi"] == described["description_fi"]
        assert row["description_en"] not in row["behaviour_en"]
        assert row["description_fi"] not in row["behaviour_fi"]
        detail = client.get(f"/api/scenarios/{row['slug']}", headers=headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["behaviour_en"] == row["behaviour_en"]


def test_four_uploads_pass_balance_history_for_every_question(client: TestClient, monkeypatch):
    """cash_and_invoices.json stays on the prompt beside monthly reports and input."""
    import json

    from payloq_api.services import session_upload as su
    from payloq_llm.prompts import interpretation_prompt

    su.clear_session("payloq")
    headers = _headers(client)
    root = Path(__file__).resolve().parents[1]
    cash = (root / "scenarios" / "good" / "cash_and_invoices.json").read_bytes()
    source = (root / "scenarios" / "good" / "input.json").read_bytes()
    monthly = json.dumps(
        {"months": [{"month": f"2026-{index:02d}", "blob": "m" * 800} for index in range(1, 41)]}
    ).encode()
    uploaded = client.post(
        "/api/company-data/upload",
        headers=headers,
        files=[
            ("files", ("cash_and_invoices.json", cash, "application/json")),
            ("files", ("monthly_reports.json", monthly, "application/json")),
            ("files", ("input.json", source, "application/json")),
            ("files", ("answer_key.json", b'{"questions":[]}', "application/json")),
        ],
    )
    assert uploaded.status_code == 200, uploaded.text
    names = uploaded.json()["filenames"]
    assert names == [
        "cash_and_invoices.json",
        "monthly_reports.json",
        "input.json",
        "answer_key.json",
    ]

    captured: list[tuple[str, dict]] = []

    class Recorder:
        def interpret_figures(self, question: str, figures: dict) -> str:
            captured.append((question, figures))
            if len(captured) == 1:
                return "Only monthly reports are available."
            row = figures["balance_history"][0]
            return f"On {row['date']} the balance was {float(row['balance']):.2f} EUR."

    monkeypatch.setattr("payloq_api.routers.company_data.get_adapter", lambda *_a, **_k: Recorder())

    question = "Which week had the largest drop?"
    # The first answer is rejected; the chat asks once more with the reason.
    retried = client.post(
        "/api/company-data/chat",
        headers=headers,
        json={"question": question, "language": "en", "ollama_model": "qwen2.5:7b"},
    )
    assert retried.status_code == 200, retried.text
    assert "only monthly" not in retried.json()["answer"].lower()
    assert captured[0][0] == question
    assert captured[1][0].startswith(question)
    assert "monthly reports are available" in captured[1][0]
    history = captured[0][1]["balance_history"]
    assert any(row.get("balance") == 287739 for row in history)
    assert captured[0][1].get("monthly_reports") is not None
    assert "input" in captured[0][1]
    prompt = interpretation_prompt(question, captured[0][1])
    assert "do not answer that only monthly reports are available" in prompt.lower()

    assert captured[1][1]["balance_history"]

    monthly_question = "What do the monthly reports show?"
    again = client.post(
        "/api/company-data/chat",
        headers=headers,
        json={"question": monthly_question, "language": "en", "ollama_model": "qwen2.5:7b"},
    )
    assert again.status_code == 200, again.text
    assert captured[2][0] == monthly_question
    assert any(row.get("balance") == 287739 for row in captured[2][1]["balance_history"])
    su.clear_session("payloq")


def test_situation_report_retries_a_rejected_answer(client: TestClient, monkeypatch):
    """A misstated amount is sent back to the model with the reason before the report fails."""
    from payloq_api.services import session_upload as su

    su.clear_session("payloq")
    headers = _headers(client)
    root = Path(__file__).resolve().parents[1]
    cash = (root / "scenarios" / "good" / "cash_and_invoices.json").read_bytes()
    uploaded = client.post(
        "/api/company-data/upload",
        headers=headers,
        files=[("files", ("cash_and_invoices.json", cash, "application/json"))],
    )
    assert uploaded.status_code == 200, uploaded.text

    asked: list[str] = []

    class Misstates:
        def __init__(self, good_after: int) -> None:
            self.good_after = good_after

        def interpret_figures(self, question: str, figures: dict) -> str:
            asked.append(question)
            if len(asked) <= self.good_after:
                return "Kassa on 3 300 000 €."
            return "Kassa on 330 000 €."

    body = {"language": "fi", "ollama_model": "qwen2.5:7b"}
    monkeypatch.setattr(
        "payloq_api.routers.company_data.get_adapter", lambda *_a, **_k: Misstates(1)
    )
    fixed = client.post("/api/company-data/situation-report", headers=headers, json=body)
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["answer"] == "Kassa on 330 000 €."
    assert len(asked) == 2
    assert "3300000.00" in asked[1]
    assert "same magnitude" in asked[1] or "suuruusluokassa" in asked[1]

    asked.clear()
    monkeypatch.setattr(
        "payloq_api.routers.company_data.get_adapter", lambda *_a, **_k: Misstates(99)
    )
    failed = client.post("/api/company-data/situation-report", headers=headers, json=body)
    assert failed.status_code == 422, failed.text
    assert "3300000.00" in failed.text
    assert len(asked) == 3
    su.clear_session("payloq")


def test_ollama_context_fits_the_whole_prompt() -> None:
    from payloq_llm.adapters import ollama_num_ctx

    assert ollama_num_ctx("short") == 4096
    big = ollama_num_ctx("x" * 17_000, "system rules " * 50)
    assert big >= 17_000 / 2.5 + 1536
    assert big % 2048 == 0
    assert ollama_num_ctx("x" * 10_000_000) == 32768


def test_situation_report_is_not_copied_into_the_chat(client: TestClient, monkeypatch):
    from payloq_api.services import session_upload as su

    su.clear_session("payloq")
    headers = _headers(client)
    root = Path(__file__).resolve().parents[1]
    cash = (root / "scenarios" / "good" / "cash_and_invoices.json").read_bytes()
    client.post(
        "/api/company-data/upload",
        headers=headers,
        files=[("files", ("cash_and_invoices.json", cash, "application/json"))],
    )

    class Fixed:
        def interpret_figures(self, question: str, figures: dict) -> str:
            return "Kassa on 330 000 €."

    monkeypatch.setattr("payloq_api.routers.company_data.get_adapter", lambda *_a, **_k: Fixed())
    res = client.post(
        "/api/company-data/situation-report",
        headers=headers,
        json={"language": "fi", "ollama_model": "qwen2.5:7b"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["session"]["situation_report"] == "Kassa on 330 000 €."
    assert res.json()["session"]["chat"] == []
    su.clear_session("payloq")


def test_scenario_outcome_shows_how_each_preset_behaves(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    later = client.get("/api/scenarios/cash_turning_critical_later/outcome", headers=headers)
    assert later.status_code == 200, later.text
    body = later.json()
    assert body["checks_ok"] is True
    assert all(row["met"] for row in body["expectations"])
    assert all(p["balance"] > 0 for p in body["balance_history"])
    assert 3 <= body["months_of_cash_left"] <= 8
    assert body["dso_end_days"] > body["dso_start_days"]

    critical = client.get("/api/scenarios/cash_critical/outcome", headers=headers).json()
    assert critical["first_negative_projection"]["week"] <= 4
    rows = {row["input_name"]: row for row in critical["field_summary"]}
    assert rows["one_off_events"]["display_en"] != "—"
    assert "pv" not in rows["dso_days"]["display_en"]
    assert rows["growth_per_month_percent"]["display_en"] == "0%"

    broken = client.get("/api/scenarios/invoices_out_of_balance/outcome", headers=headers).json()
    assert broken["deliberately_broken"] is True
    assert broken["checks_ok"] is True  # VR-05 fails, as the test case intends

    titles = {s["slug"]: s["title_en"] for s in client.get("/api/scenarios", headers=headers).json()}
    assert "TEST_ONLY_BROKEN" not in titles["invoices_out_of_balance"]

    assert client.get("/api/scenarios/nope/outcome", headers=headers).status_code == 404


def test_run_detail_names_the_chat_model_and_lists_one_workbook(client: TestClient):
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 42, "write_xlsx": True},
    ).json()
    workbooks = [a for a in run["artifacts"] if a.endswith(".xlsx")]
    assert workbooks == ["scenario_good.xlsx"]

    detail = client.get(f"/api/runs/{run['id']}", headers=headers).json()
    assert detail["chat_default_model"] == get_settings().ollama_model
    # No race has been run in this store, so there is no benchmark recommendation.
    assert detail["chat_recommended_model"] is None


def test_every_chat_question_is_kept_with_the_run(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from payloq_llm.answer_model import ModelUnavailable

    headers = _headers(client)
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "weak", "seed": 5, "write_xlsx": False, "compare": False},
    ).json()
    run_id = run["id"]
    assert client.get(f"/api/runs/{run_id}/chat/history", headers=headers).json() == {"items": []}

    ok = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"preset": "cash_negative", "language": "en", "llm": "stub"},
    )
    assert ok.status_code == 200, ok.text

    def boom(*_args, **_kwargs):
        raise ModelUnavailable("No model is available.")

    monkeypatch.setattr("payloq_api.routers.runs.resolve_run_chat_llm", boom)
    failed = client.post(
        f"/api/runs/{run_id}/chat",
        headers=headers,
        json={"question": "What is the ending cash?", "language": "en"},
    )
    assert failed.status_code == 503

    items = client.get(f"/api/runs/{run_id}/chat/history", headers=headers).json()["items"]
    assert [i["status"] for i in items] == ["answered", "failed"]
    assert items[0]["answer"] and items[0]["question"]
    assert items[1]["question"] == "What is the ending cash?"
    assert items[1]["reason"] == "No model is available."

    detail = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert "chat_history.json" in detail["artifacts"]

    assert client.delete(f"/api/runs/{run_id}/chat/history", headers=headers).status_code == 200
    assert client.get(f"/api/runs/{run_id}/chat/history", headers=headers).json() == {"items": []}


def test_excel_tabs_are_listed_for_the_run_pdf(client: TestClient):
    headers = _headers(client)
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "weak", "seed": 5, "write_xlsx": True, "compare": False},
    ).json()
    xlsx = next(name for name in run["artifacts"] if name.endswith(".xlsx"))
    res = client.get(f"/api/runs/{run['id']}/artifacts/{xlsx}/sheets", headers=headers)
    assert res.status_code == 200, res.text
    sheets = res.json()["sheets"]
    assert len(sheets) > 1
    for sheet in sheets:
        assert sheet["name"] and sheet["header"]
        assert sheet["rows"] >= 0 and sheet["columns"] >= len(sheet["header"]) > 0

    missing = client.get(f"/api/runs/{run['id']}/artifacts/input.json/sheets", headers=headers)
    assert missing.status_code == 404


def test_withheld_question_keeps_the_draft_for_review(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    from payloq_llm.answer_checker import AnswerRejected

    headers = _headers(client)
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "weak", "seed": 5, "write_xlsx": False, "compare": False},
    ).json()

    def rejected(*_args, **_kwargs):
        raise AnswerRejected(["1.00 is not in the figures."], "Cash is 1 EUR.")

    monkeypatch.setattr("payloq_api.routers.runs.chat_on_run", rejected)
    res = client.post(
        f"/api/runs/{run['id']}/chat",
        headers=headers,
        json={"question": "What is cash?", "language": "en", "llm": "stub"},
    )
    assert res.status_code == 422
    assert "Cash is 1 EUR." not in res.text
    item = client.get(f"/api/runs/{run['id']}/chat/history", headers=headers).json()["items"][-1]
    assert item["status"] == "withheld"
    assert item["answer"] is None
    assert item["withheld_draft"] == "Cash is 1 EUR."


def test_preset_can_be_generated_with_user_changes(client: TestClient):
    headers = _headers(client)
    outcome = client.get("/api/scenarios/good/outcome", headers=headers).json()
    fields = {f["path"]: f for f in outcome["editable_fields"]}
    assert "options.company_size" in fields and "options.months" in fields
    start = fields["parameters_from_language_model.monthly_revenue_start_eur"]["value"]
    assert start == 205000

    body = {
        "scenario_slug": "good",
        "seed": 7,
        "compare": False,
        "overrides": {
            "parameters_from_language_model.monthly_revenue_start_eur": start * 1.1,
            "options.months": 18,
            "parameters_from_language_model.dso_days": "",  # empty means keep
        },
    }
    run = client.post("/api/generate/preset", headers=headers, json=body)
    assert run.status_code == 200, run.text
    run = run.json()
    changes = run["pack_summary"]["changes"]
    assert {c["path"] for c in changes} == {
        "parameters_from_language_model.monthly_revenue_start_eur",
        "options.months",
    }
    used = client.get(f"/api/runs/{run['id']}/artifacts/input.json", headers=headers).json()
    assert used["options"]["months"] == 18
    assert used["parameters_from_language_model"]["monthly_revenue_start_eur"] == start * 1.1

    same = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 7, "compare": False, "overrides": {"options.months": 12}},
    )
    assert same.status_code == 200, same.text
    assert "changes" not in same.json()["pack_summary"]

    for bad in ({"options.nope": 1}, {"parameters_from_language_model.dso_days": "abc"}):
        res = client.post(
            "/api/generate/preset",
            headers=headers,
            json={"scenario_slug": "good", "compare": False, "overrides": bad},
        )
        assert res.status_code == 422, res.text


def test_scenario_outcome_preview_with_changes(client: TestClient):
    headers = _headers(client)
    res = client.post(
        "/api/scenarios/good/outcome",
        headers=headers,
        json={
            "seed": 3,
            "overrides": {"options.company_size": "large"},
            "scale_money_to_size": True,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    paths = [c["path"] for c in body["changes"]]
    assert paths == ["options.company_size", "scale_money_to_size"]
    assert body["expectations"]
    fields = {f["path"]: f["value"] for f in body["editable_fields"]}
    assert fields["options.company_size"] == "large"
    assert fields["parameters_from_language_model.monthly_revenue_start_eur"] > 205000

    bad = client.post(
        "/api/scenarios/good/outcome", headers=headers, json={"overrides": {"x.y": 1}}
    )
    assert bad.status_code == 422


def test_a_run_broken_on_purpose_is_not_an_error(client: TestClient):
    headers = _headers(client)
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "invoices_out_of_balance", "seed": 42, "compare": False},
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] == "ok"
    assert body["validation_ok"] is False
    assert body["error_message"] is None
    intended = body["intended_failure"]
    error_codes = [i["code"] for i in body["validation_json"]["issues"] if i["severity"] == "error"]
    assert intended["codes"] == error_codes and error_codes
    assert intended["en"] and intended["fi"]
    # Internal test markers never reach text meant for people.
    assert "TEST_ONLY" not in json.dumps(body["pack_summary"])
    again = client.get(f"/api/runs/{body['id']}", headers=headers).json()
    assert again["intended_failure"] == intended

    normal = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 42, "compare": False},
    ).json()
    assert normal["intended_failure"] is None


def test_internal_markers_are_removed_from_text():
    from payloq_api.services.intended_failure import strip_internal_markers

    assert strip_internal_markers("TEST_ONLY_BROKEN base params; ok") == "base params; ok"
    assert strip_internal_markers({"a": ["x TEST_ONLY_BROKEN: y"], "n": 3}) == {"a": ["x y"], "n": 3}
    assert strip_internal_markers("TEST_ONLY_BROKEN — note") == "note"
    assert strip_internal_markers("breaks VR-05 on purpose (VR-05).") == "breaks on purpose."


def test_checks_are_described_in_plain_language(client: TestClient):
    from payloq_validate.plain_text import plain_title, with_plain_titles

    assert plain_title("ar_vs_sales")[0].startswith("The open sales invoices")
    assert plain_title("behaviour_anything_new")[1]
    assert plain_title("no_such_check") == plain_title("another_unknown")
    shown = with_plain_titles({"issues": [{"code": "bs_balance", "message": "2026-01: assets 1 != 2", "severity": "error"}]})
    issue = shown["issues"][0]
    assert issue["title_en"] and issue["title_fi"] and issue["explanation"] is None

    headers = _headers(client)
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "invoices_out_of_balance", "seed": 42, "compare": False},
    ).json()
    text = json.dumps({k: run[k] for k in ("intended_failure", "pack_summary")})
    for jargon in ("VR-", "TEST_ONLY", "ar_vs_sales:"):
        assert jargon not in text.replace('"ar_vs_sales"', "")
    titles = [i["title_en"] for i in run["validation_json"]["issues"]]
    assert all(titles)
    outcome = client.get("/api/scenarios/invoices_out_of_balance/outcome", headers=headers).json()
    assert outcome["problem_titles"] and all(p["en"] and p["fi"] for p in outcome["problem_titles"])


def test_seed_must_be_between_0_and_100(client: TestClient):
    headers = _headers(client)
    for seed in (-1, 101):
        res = client.post(
            "/api/generate/preset",
            headers=headers,
            json={"scenario_slug": "good", "seed": seed, "compare": False},
        )
        assert res.status_code == 422, res.text
        preview = client.post("/api/scenarios/good/outcome", headers=headers, json={"seed": seed})
        assert preview.status_code == 422
    ok = client.post(
        "/api/generate/preset",
        headers=headers,
        json={"scenario_slug": "good", "seed": 100, "compare": False},
    )
    assert ok.status_code == 200, ok.text


def test_the_api_passes_the_choice_to_the_generator(client: TestClient) -> None:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    run = client.post(
        "/api/generate/preset",
        headers=headers,
        json={
            "scenario_slug": "good",
            "seed": 42,
            "compare": False,
            "output": {"invoice_count": 20, "projection_weeks": 12, "csv": True},
        },
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] == "ok"
    assert len(body["pack_summary"]["projection"]) == 12
    assert "projection.csv" in body["artifacts"]
    download = client.get(f"/api/runs/{body['id']}/artifacts/projection.csv", headers=headers)
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
