"""Cloud reference adapter. Network is mocked. The API key stays out of logs."""

from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from cross_scenario.suite import fixture_ids, preset_ids
from payloq_api.config import Settings
from payloq_benchmark.cloud_cost import (
    EXTRA_INPUT_TOKENS,
    EXTRA_OUTPUT_TOKENS,
    EXTRACT_INPUT_TOKENS,
    EXTRACT_OUTPUT_TOKENS,
    INTERPRET_INPUT_TOKENS,
    INTERPRET_OUTPUT_TOKENS,
    JUDGE_INPUT_TOKENS,
    JUDGE_OUTPUT_TOKENS,
    PROBE_INPUT_TOKENS,
    PROBE_OUTPUT_TOKENS,
    estimate_full_scorecard,
    format_full_scorecard_estimate,
)
from payloq_benchmark.config import BenchmarkConfig
from payloq_benchmark.runner import run_benchmark
from payloq_llm.adapters import get_adapter
from payloq_llm.cloud_anthropic import (
    OPENROUTER_MODEL_SLUG,
    SYNTHETIC_SCENARIO_IDS,
    AnthropicCloudAdapter,
    CloudReferenceDisabled,
    CloudReferenceError,
    CloudReferenceRefused,
    build_cloud_adapter,
    cloud_reference_enabled,
    cloud_transport_name,
    set_cloud_transport,
)
from payloq_llm.cloud_openrouter import OPENROUTER_CHAT_URL, OpenRouterCloudAdapter

FAKE_KEY = "sk-ant-fake-TESTKEY-not-real"
FAKE_OR_KEY = "sk-or-v1-fake-OPENROUTER-not-real"
REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_live_http(monkeypatch: pytest.MonkeyPatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("live HTTP is not allowed in this test")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.delenv("PAYLOQ_CLOUD_BENCH", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    set_cloud_transport(None)
    yield
    set_cloud_transport(None)


def _ok_payload(text: str) -> dict:
    return {
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 11, "output_tokens": 7},
        "model": "claude-sonnet-5-5",
    }


def test_flag_off_skips_without_http() -> None:
    called = False

    def transport(_payload, _headers):
        nonlocal called
        called = True
        return _ok_payload("nope")

    adapter = AnthropicCloudAdapter(
        api_key=FAKE_KEY,
        scenario_id="good",
        transport=transport,
        enabled=False,
    )
    with pytest.raises(CloudReferenceDisabled):
        adapter.interpret_figures("Why?", {"cash_end": 1})
    assert called is False
    assert cloud_reference_enabled() is False


def test_mocked_success_logs_metrics_and_masks_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="payloq.cloud")

    def transport(payload, headers):
        assert headers["x-api-key"] == FAKE_KEY
        assert payload["model"] == "claude-sonnet-5-5"
        return _ok_payload("Cash follows the given figures.")

    adapter = AnthropicCloudAdapter(
        api_key=FAKE_KEY,
        scenario_id="good",
        transport=transport,
        enabled=True,
    )
    text = adapter.interpret_figures("Why does cash change?", {"cash_end": 10})
    assert "given figures" in text
    metrics = adapter.last_call_metrics or {}
    assert metrics["model"] == "claude-sonnet-5-5"
    assert metrics["tokens_in"] == 11
    assert metrics["tokens_out"] == 7
    assert metrics["latency_ms"] >= 0
    assert metrics["est_cost_eur"] > 0
    assert FAKE_KEY not in caplog.text
    assert FAKE_KEY not in repr(adapter)
    assert "claude-sonnet-5-5" in caplog.text
    assert "tokens_in=11" in caplog.text
    assert "tokens_out=7" in caplog.text
    assert "est_cost_eur" in caplog.text
    assert "latency_ms" in caplog.text


def test_error_masks_fake_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="payloq.cloud")

    def transport(_payload, headers):
        raise RuntimeError(f"upstream failed key={headers['x-api-key']}")

    adapter = AnthropicCloudAdapter(
        api_key=FAKE_KEY,
        scenario_id="good",
        transport=transport,
        enabled=True,
    )
    with pytest.raises(CloudReferenceError) as exc:
        adapter.chat("score this")
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in caplog.text
    assert "****" in str(exc.value)


def test_refuses_non_synthetic() -> None:
    called = False

    def transport(_payload, _headers):
        nonlocal called
        called = True
        return _ok_payload("{}")

    adapter = AnthropicCloudAdapter(
        api_key=FAKE_KEY,
        transport=transport,
        enabled=True,
    )
    with pytest.raises(CloudReferenceRefused):
        adapter.bind_scenario("acme-real-books")
    with pytest.raises(CloudReferenceRefused):
        adapter.extract_parameters("fi", "en", {"scenario_id": "uploaded-customer"})
    assert called is False


def test_synthetic_allowlist_covers_presets_and_fixtures() -> None:
    assert set(preset_ids(REPO)).issubset(SYNTHETIC_SCENARIO_IDS)
    assert set(fixture_ids(REPO)).issubset(SYNTHETIC_SCENARIO_IDS)


def test_settings_flag_defaults_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    settings = Settings()
    assert settings.cloud_bench is True
    assert settings.cloud_reference_enabled is False
    assert "anthropic_api_key" not in Settings.model_fields
    assert "openrouter_api_key" not in Settings.model_fields
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    assert settings.cloud_reference_enabled is True
    assert cloud_transport_name() == "anthropic"
    dumped = json.dumps(settings.model_dump(mode="json"))
    assert FAKE_KEY not in dumped
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR_KEY)
    assert settings.cloud_reference_enabled is True
    assert cloud_transport_name() == "openrouter"
    dumped = json.dumps(settings.model_dump(mode="json"))
    assert FAKE_KEY not in dumped
    assert FAKE_OR_KEY not in dumped


def test_scorecard_cloud_row_skipped_when_flag_off(tmp_path: Path) -> None:
    cfg = BenchmarkConfig(
        scenario_ids=["good"],
        models=[
            {
                "id": "cloud:claude-sonnet-5-5",
                "adapter": "anthropic",
                "model": "claude-sonnet-5-5",
                "tier": "cloud_reference",
            }
        ],
        out_dir=tmp_path / "off",
        judge={"enabled": True, "adapter": "anthropic", "model": "claude-sonnet-5-5"},
        write_spotcheck=False,
    )
    result = run_benchmark(cfg, scenarios_root=REPO)
    assert result.runs == []
    assert result.summary["judge_skipped"]["adapter"] == "anthropic"
    assert "No live call" in result.summary["judge_skipped"]["reason"]
    skipped = result.summary["skipped_models"]
    assert skipped[0]["label"] == "cloud reference"
    scorecard = json.loads((tmp_path / "off" / "scorecard.json").read_text(encoding="utf-8"))
    row = scorecard["by_model"][0]
    assert row["label"] == "cloud reference"
    assert row["excluded_from_local_recommendation"] is True
    assert result.summary["local_recommendation_models"] == []
    assert result.summary["cloud_cost_estimate"]["live_call"] is False
    blob = (tmp_path / "off" / "results.json").read_text(encoding="utf-8")
    assert FAKE_KEY not in blob


def test_mocked_judge_does_not_score_itself(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO, logger="payloq.cloud")
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def transport(payload, headers):
        assert headers["x-api-key"] == FAKE_KEY
        text = payload["messages"][-1]["content"]
        if "Score ONLY" in text:
            body = json.dumps(
                {
                    "factual": 0.8,
                    "understandable": 0.8,
                    "no_invented_causes": 0.8,
                    "overall": 0.8,
                    "notes": "mock-judge",
                }
            )
        else:
            body = "Cash end is taken from the given figures."
        return _ok_payload(body)

    set_cloud_transport(transport)
    cfg = BenchmarkConfig(
        scenario_ids=["good"],
        models=[
            "stub",
            {
                "id": "cloud:claude-sonnet-5-5",
                "adapter": "anthropic",
                "model": "claude-sonnet-5-5",
                "tier": "cloud_reference",
            },
        ],
        out_dir=tmp_path / "on",
        judge={"enabled": True, "adapter": "anthropic", "model": "claude-sonnet-5-5"},
        write_spotcheck=False,
    )
    result = run_benchmark(cfg, scenarios_root=REPO)
    stub_rows = [r for r in result.runs if r.model == "stub" and r.scenario_id == "good"]
    cloud_rows = [
        r for r in result.runs if r.model == "cloud:claude-sonnet-5-5" and r.scenario_id == "good"
    ]
    assert stub_rows[0].judge_score == pytest.approx(0.8)
    assert cloud_rows[0].judge_score is None
    assert "not a compare candidate" in (cloud_rows[0].detail.get("judge_skipped") or "")
    assert cloud_rows[0].detail.get("label") == "cloud reference"
    assert "cloud:claude-sonnet-5-5" not in result.summary["local_recommendation_models"]
    scorecard = json.loads((tmp_path / "on" / "scorecard.json").read_text(encoding="utf-8"))
    cloud = next(row for row in scorecard["by_model"] if row["model"] == "cloud:claude-sonnet-5-5")
    assert cloud["label"] == "cloud reference"
    assert cloud["excluded_from_local_recommendation"] is True
    blob = (tmp_path / "on" / "results.json").read_text(encoding="utf-8")
    assert FAKE_KEY not in blob
    assert FAKE_KEY not in caplog.text


def test_local_judge_is_not_called(tmp_path: Path) -> None:
    cfg = BenchmarkConfig(
        scenario_ids=["good"],
        models=["stub"],
        out_dir=tmp_path / "local",
        judge={"enabled": True, "adapter": "ollama", "model": "qwen2.5:7b"},
        write_spotcheck=False,
    )
    result = run_benchmark(cfg, scenarios_root=REPO)
    assert "local judges are not used" in result.summary["judge_skipped"]["reason"]
    assert all(r.judge_score is None for r in result.runs)


def test_full_scorecard_cost_estimate_is_a_ceiling() -> None:
    est = estimate_full_scorecard(REPO)
    assert est["live_call"] is False
    assert est["model"] == "claude-sonnet-5-5"
    assert est["cloud_reference_judged"] is False
    assert est["stub_judged"] is False
    assert est["n_local_models"] == 12
    assert est["n_cloud_models"] == 1
    assert est["n_scenarios"] == 3
    assert est["judge_calls"] == 12 * 3
    expected_in = (
        est["judge_calls"] * JUDGE_INPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * EXTRACT_INPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * est["n_probes"] * PROBE_INPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * INTERPRET_INPUT_TOKENS
        + est["cloud_extra_calls"] * EXTRA_INPUT_TOKENS
    )
    expected_out = (
        est["judge_calls"] * JUDGE_OUTPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * EXTRACT_OUTPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * est["n_probes"] * PROBE_OUTPUT_TOKENS
        + est["n_cloud_models"] * est["n_scenarios"] * INTERPRET_OUTPUT_TOKENS
        + est["cloud_extra_calls"] * EXTRA_OUTPUT_TOKENS
    )
    assert est["input_tokens"] == expected_in
    assert est["output_tokens"] == expected_out
    assert est["total_eur"] > 0
    text = format_full_scorecard_estimate(REPO)
    assert "No API call" in text
    assert FAKE_KEY not in text
    assert FAKE_OR_KEY not in text
    assert "claude-sonnet-5-5" in text


def _or_payload(text: str) -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
        "model": OPENROUTER_MODEL_SLUG,
    }


def test_openrouter_is_primary_and_masks_fake_keys(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO, logger="payloq.cloud")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def transport(payload, headers):
        assert headers["authorization"] == f"Bearer {FAKE_OR_KEY}"
        assert "x-api-key" not in {k.lower() for k in headers}
        assert FAKE_KEY not in json.dumps(payload)
        assert FAKE_OR_KEY not in json.dumps(payload)
        assert payload["model"] == OPENROUTER_MODEL_SLUG
        assert payload["model"] != "claude-sonnet-5-5"
        assert payload["max_tokens"] == 8192
        assert payload["reasoning"] == {"exclude": True}
        assert payload["messages"][-1]["role"] == "user"
        user = payload["messages"][-1]["content"]
        if "Why does cash change?" in user:
            assert payload["messages"][0]["role"] == "system"
        if "upstream" in payload["messages"][-1]["content"]:
            raise RuntimeError(f"upstream failed key={headers['authorization']} alt={FAKE_KEY}")
        if "list-form" in payload["messages"][-1]["content"]:
            body = _or_payload("from parts")
            body["choices"][0]["message"]["content"] = [
                {"type": "text", "text": "from parts"}
            ]
            return body
        return _or_payload("Cash follows the given figures.")

    adapter = OpenRouterCloudAdapter(
        api_key=FAKE_OR_KEY,
        model="some-other-model",
        scenario_id="good",
        transport=transport,
        enabled=True,
    )
    assert adapter.model == "claude-sonnet-5-5"
    text = adapter.interpret_figures("Why does cash change?", {"cash_end": 10})
    assert "given figures" in text
    assert adapter.chat("list-form please") == "from parts"
    metrics = adapter.last_call_metrics or {}
    assert metrics["model"] == "claude-sonnet-5-5"
    assert metrics["provider_model"] == OPENROUTER_MODEL_SLUG
    assert metrics["transport"] == "openrouter"
    assert metrics["tokens_in"] == 11
    assert metrics["tokens_out"] == 7
    assert FAKE_OR_KEY not in caplog.text
    assert FAKE_OR_KEY not in repr(adapter)
    assert "claude-sonnet-5-5" in caplog.text

    with pytest.raises(CloudReferenceError) as exc:
        adapter.chat(f"upstream please echo {FAKE_OR_KEY}")
    assert FAKE_OR_KEY not in str(exc.value)
    assert FAKE_KEY not in str(exc.value)
    assert "****" in str(exc.value)
    assert FAKE_OR_KEY not in caplog.text
    assert FAKE_KEY not in caplog.text


def test_openrouter_http_error_masks_both_fake_keys(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="payloq.cloud")
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def fake_urlopen(req, timeout=0):
        _ = timeout
        assert req.full_url == OPENROUTER_CHAT_URL
        raw = req.data.decode("utf-8") if isinstance(req.data, bytes) else ""
        assert FAKE_OR_KEY not in raw
        assert FAKE_KEY not in raw
        assert req.get_header("Authorization") == f"Bearer {FAKE_OR_KEY}"
        body = f"unauthorized key={FAKE_OR_KEY} also {FAKE_KEY}".encode()
        raise urllib.error.HTTPError(req.full_url, 401, "unauthorized", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    adapter = build_cloud_adapter(scenario_id="good")
    assert isinstance(adapter, OpenRouterCloudAdapter)
    assert isinstance(get_adapter("anthropic"), OpenRouterCloudAdapter)
    with pytest.raises(CloudReferenceError) as exc:
        adapter.chat("score this")
    message = str(exc.value)
    assert FAKE_OR_KEY not in message
    assert FAKE_KEY not in message
    assert "OpenRouter HTTP 401" in message
    assert "****" in message
    assert FAKE_OR_KEY not in caplog.text
    assert FAKE_KEY not in caplog.text


def test_openrouter_preferred_over_anthropic_for_judge(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO, logger="payloq.cloud")
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def transport(payload, headers):
        assert headers["authorization"] == f"Bearer {FAKE_OR_KEY}"
        assert payload["model"] == "anthropic/claude-sonnet-5.5"
        text = payload["messages"][-1]["content"]
        if "Score ONLY" in text:
            body = json.dumps(
                {
                    "factual": 0.8,
                    "understandable": 0.8,
                    "no_invented_causes": 0.8,
                    "overall": 0.8,
                    "notes": "mock-judge",
                }
            )
        else:
            body = "Cash end is taken from the given figures."
        return _or_payload(body)

    set_cloud_transport(transport)
    cfg = BenchmarkConfig(
        scenario_ids=["good"],
        models=[
            "stub",
            {
                "id": "cloud:claude-sonnet-5-5",
                "adapter": "anthropic",
                "model": "claude-sonnet-5-5",
                "tier": "cloud_reference",
            },
        ],
        out_dir=tmp_path / "or",
        judge={"enabled": True, "adapter": "anthropic", "model": "claude-sonnet-5-5"},
        write_spotcheck=False,
    )
    result = run_benchmark(cfg, scenarios_root=REPO)
    stub_rows = [r for r in result.runs if r.model == "stub" and r.scenario_id == "good"]
    cloud_rows = [
        r for r in result.runs if r.model == "cloud:claude-sonnet-5-5" and r.scenario_id == "good"
    ]
    assert stub_rows[0].judge_score == pytest.approx(0.8)
    assert cloud_rows[0].judge_score is None
    assert "not a compare candidate" in (cloud_rows[0].detail.get("judge_skipped") or "")
    assert "cloud:claude-sonnet-5-5" not in result.summary["local_recommendation_models"]
    blob = (tmp_path / "or" / "results.json").read_text(encoding="utf-8")
    assert FAKE_OR_KEY not in blob
    assert FAKE_KEY not in blob
    assert FAKE_OR_KEY not in caplog.text
    assert FAKE_KEY not in caplog.text
    assert OPENROUTER_MODEL_SLUG == "anthropic/claude-sonnet-5.5"


def test_flag_without_key_stays_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    assert cloud_reference_enabled() is False
    monkeypatch.delenv("PAYLOQ_CLOUD_BENCH", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR_KEY)
    assert cloud_reference_enabled() is False


def test_anthropic_key_alone_keeps_direct_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def transport(payload, headers):
        assert headers["x-api-key"] == FAKE_KEY
        assert payload["model"] == "claude-sonnet-5-5"
        return _ok_payload("direct anthropic reply")

    set_cloud_transport(transport)
    adapter = build_cloud_adapter(scenario_id="good")
    assert type(adapter) is AnthropicCloudAdapter
    assert adapter.chat("hello") == "direct anthropic reply"
