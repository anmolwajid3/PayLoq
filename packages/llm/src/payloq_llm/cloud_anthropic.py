"""Anthropic cloud reference adapter.

The cloud reference model is the only benchmark judge. It is also a comparison
row labelled ``cloud reference`` and is never a local recommendation candidate.
Calls stay off unless ``PAYLOQ_CLOUD_BENCH=1`` and ``ANTHROPIC_API_KEY`` are
both set. This module does not read a key from disk and does not log the key.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from payloq_schemas.models import InvoiceDescriptiveTexts

from payloq_llm.adapters import LlmAdapter
from payloq_llm.prompts import (
    INTERPRETATION_SYSTEM,
    descriptive_texts_prompt,
    interpretation_prompt,
    parameter_extraction_prompt,
)

logger = logging.getLogger("payloq.cloud")

CLOUD_REFERENCE_MODEL = "claude-sonnet-5-5"
CLOUD_REFERENCE_LABEL = "cloud reference"
ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

# Planning rates for a Sonnet-class model. Not an Anthropic invoice.
# Input 3 USD / million tokens, output 15 USD / million tokens, 0.92 USD→EUR.
CLOUD_USD_PER_MTOK_INPUT = 3.0
CLOUD_USD_PER_MTOK_OUTPUT = 15.0
CLOUD_USD_TO_EUR = 0.92

# Ready-made presets, generator harness fixtures, and in-repo bench extras.
# A test checks this set covers every preset directory and harness fixture id.
SYNTHETIC_SCENARIO_IDS = frozenset(
    {
        "good",
        "weak",
        "cash_critical",
        "cash_turning_critical_later",
        "invoices_out_of_balance",
        "test_only_broken",
        "cash_in_trouble",
        "cash_turning_critical",
        "vague",
        "fully_stated",
        "partly_stated",
        "one_off_inflow",
        "no_one_off",
        "annual_revenue",
        "months_24",
        "finnish",
        "task1_extra",
    }
)

Transport = Callable[[dict[str, Any], dict[str, str]], dict[str, Any]]

_TRANSPORT_OVERRIDE: Transport | None = None


class CloudReferenceError(RuntimeError):
    """Cloud reference failed. The message must not contain the API key."""


class CloudReferenceDisabled(CloudReferenceError):
    """PAYLOQ_CLOUD_BENCH and ANTHROPIC_API_KEY are not both set."""


class CloudReferenceRefused(CloudReferenceError):
    """Input is outside the synthetic scenario set."""


def cloud_reference_enabled() -> bool:
    """True only when the bench flag and the API key are both present."""
    flag = os.environ.get("PAYLOQ_CLOUD_BENCH", "").strip().lower()
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return flag in {"1", "true", "yes", "on"} and bool(key)


def mask_api_key(text: str, secret: str | None) -> str:
    """Replace the raw key with a short masked token. Empty secret is a no-op."""
    if not text or not secret:
        return text
    if secret not in text:
        return text
    return text.replace(secret, _masked_token(secret))


def _masked_token(secret: str) -> str:
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}…****"


def estimate_call_cost_eur(tokens_in: int, tokens_out: int) -> float:
    """EUR estimate for one Messages API call at the planning rates."""
    usd = (max(tokens_in, 0) / 1_000_000) * CLOUD_USD_PER_MTOK_INPUT
    usd += (max(tokens_out, 0) / 1_000_000) * CLOUD_USD_PER_MTOK_OUTPUT
    return round(usd * CLOUD_USD_TO_EUR, 6)


def set_cloud_transport(transport: Transport | None) -> None:
    """Test seam. Production leaves this unset so calls use urllib."""
    global _TRANSPORT_OVERRIDE
    _TRANSPORT_OVERRIDE = transport


class _MaskSecretFilter(logging.Filter):
    def __init__(self, secret: str) -> None:
        super().__init__()
        self._secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        secret = self._secret
        if secret and secret in record.getMessage():
            record.msg = mask_api_key(record.getMessage(), secret)
            record.args = ()
        return True


def _install_mask(secret: str) -> None:
    if not secret:
        return
    for existing in logger.filters:
        if isinstance(existing, _MaskSecretFilter) and existing._secret == secret:
            return
    logger.addFilter(_MaskSecretFilter(secret))


class AnthropicCloudAdapter(LlmAdapter):
    """Messages API client. Same prompts as the local adapters. Network is opt-in."""

    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = CLOUD_REFERENCE_MODEL,
        scenario_id: str | None = None,
        transport: Transport | None = None,
        enabled: bool | None = None,
        timeout_s: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.model = model or CLOUD_REFERENCE_MODEL
        self.scenario_id = scenario_id
        self._transport = transport if transport is not None else _TRANSPORT_OVERRIDE
        self._enabled = cloud_reference_enabled() if enabled is None else enabled
        self.timeout_s = timeout_s
        self.last_call_metrics: dict[str, Any] | None = None
        self.last_raw_output: str | None = None
        self.cost_eur_total = 0.0
        _install_mask(api_key)

    def __repr__(self) -> str:
        return (
            f"AnthropicCloudAdapter(model={self.model!r}, "
            f"scenario_id={self.scenario_id!r})"
        )

    def is_available(self) -> bool:
        return self._enabled

    def bind_scenario(self, scenario_id: str | None) -> None:
        self._assert_enabled()
        self._assert_synthetic(scenario_id)
        self.scenario_id = scenario_id

    def extract_parameters(
        self, description_fi: str, description_en: str, options: dict[str, Any]
    ) -> dict[str, Any]:
        from payloq_generator.consistency import require_consistent

        from payloq_llm.extract_pipeline import finalize_extracted_parameters
        from payloq_llm.parse import extract_json_object

        sid = str((options or {}).get("scenario_id") or self.scenario_id or "")
        self.bind_scenario(sid)
        prompt = parameter_extraction_prompt(description_fi, description_en, options)
        raw = self._complete(prompt)
        self.last_raw_output = raw
        try:
            data = extract_json_object(raw)
            out, _changes, stated_check = finalize_extracted_parameters(
                data,
                f"{description_fi} {description_en}",
                industry=str(options.get("industry") or ""),
                company_size=str(options.get("company_size") or ""),
                seed=int(options.get("seed") or 42),
                months=int(options.get("months") or 12),
                require_starting_cash=False,
                llm_model_name=self.model,
            )
            if not stated_check.ok:
                raise ValueError(stated_check.error_text())
            require_consistent(out)
        except CloudReferenceError:
            raise
        except (ValueError, json.JSONDecodeError) as exc:
            safe = mask_api_key(str(exc), self.api_key)
            raise CloudReferenceError(
                f"Cloud reference returned invalid parameters JSON: {safe}"
            ) from None
        return out

    def generate_invoice_texts(
        self,
        *,
        description_fi: str,
        description_en: str,
        industry: str,
        language: str = "fi",
    ) -> InvoiceDescriptiveTexts:
        from payloq_llm.parse import extract_json_object, validate_model
        from payloq_llm.text_sanitize import sanitize_invoice_texts

        self._assert_enabled()
        self._assert_synthetic(self.scenario_id)
        prompt = descriptive_texts_prompt(
            description_fi=description_fi,
            description_en=description_en,
            industry=industry,
            language=language,
        )
        raw = self._complete(prompt)
        try:
            data = extract_json_object(raw)
            data.setdefault("language", language)
            texts = validate_model(InvoiceDescriptiveTexts, data)
            return sanitize_invoice_texts(
                texts, description_fi=description_fi, description_en=description_en
            )
        except (ValueError, json.JSONDecodeError) as exc:
            safe = mask_api_key(str(exc), self.api_key)
            raise CloudReferenceError(
                f"Cloud reference returned invalid invoice texts JSON: {safe}"
            ) from None

    def interpret_figures(self, question: str, pack_summary: dict[str, Any]) -> str:
        self._assert_enabled()
        self._assert_synthetic(self.scenario_id)
        return self._complete(
            interpretation_prompt(question, pack_summary),
            system=INTERPRETATION_SYSTEM,
        )

    def chat(self, content: str, *, json_mode: bool = False) -> str:
        _ = json_mode
        self._assert_enabled()
        self._assert_synthetic(self.scenario_id)
        return self._complete(content)

    def answer_numeric_probe(
        self, probe_id: str, question: str, pack_summary: dict[str, Any]
    ) -> str:
        _ = probe_id
        self._assert_enabled()
        self._assert_synthetic(self.scenario_id)
        prompt = (
            "Answer the numeric probe using ONLY Figures JSON. "
            'Return ONLY JSON like {"value": <number-or-null>}.\n\n'
            f"Figures JSON:\n{json.dumps(pack_summary, ensure_ascii=False)}\n\n"
            f"Probe:\n{question}\n"
        )
        return self._complete(prompt)

    def _assert_enabled(self) -> None:
        if self._enabled:
            return
        raise CloudReferenceDisabled(
            "Cloud reference is off. Set PAYLOQ_CLOUD_BENCH=1 and "
            "ANTHROPIC_API_KEY. No live call was made."
        )

    def _assert_synthetic(self, scenario_id: str | None) -> None:
        if scenario_id in SYNTHETIC_SCENARIO_IDS:
            return
        raise CloudReferenceRefused(
            "Cloud reference refuses non-synthetic input "
            f"(scenario_id={scenario_id!r})."
        )

    def _complete(self, content: str, *, system: str | None = None) -> str:
        self._assert_enabled()
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": content}],
        }
        if system:
            payload["system"] = system
        headers = {
            "content-type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        }
        t0 = time.perf_counter()
        try:
            data = self._exchange(payload, headers)
        except CloudReferenceError:
            raise
        except Exception as exc:  # noqa: BLE001
            safe = mask_api_key(str(exc), self.api_key)
            self.last_call_metrics = {
                "latency_ms": (time.perf_counter() - t0) * 1000,
                "adapter": self.name,
                "model": self.model,
                "error": safe,
                "scenario_id": self.scenario_id,
            }
            logger.warning(
                "cloud reference call failed model=%s scenario=%s error=%s",
                self.model,
                self.scenario_id,
                safe,
            )
            raise CloudReferenceError(safe) from None

        text = _message_text(data)
        usage = data.get("usage") or {}
        tokens_in = int(usage.get("input_tokens") or 0)
        tokens_out = int(usage.get("output_tokens") or 0)
        latency_ms = (time.perf_counter() - t0) * 1000
        cost = estimate_call_cost_eur(tokens_in, tokens_out)
        self.cost_eur_total = round(self.cost_eur_total + cost, 6)
        self.last_call_metrics = {
            "latency_ms": latency_ms,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "adapter": self.name,
            "model": self.model,
            "est_cost_eur": cost,
            "scenario_id": self.scenario_id,
        }
        logger.info(
            "cloud reference model=%s scenario=%s tokens_in=%s tokens_out=%s "
            "latency_ms=%.1f est_cost_eur=%.6f",
            self.model,
            self.scenario_id,
            tokens_in,
            tokens_out,
            latency_ms,
            cost,
        )
        return text

    def _exchange(self, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        if self._transport is not None:
            data = self._transport(payload, headers)
            if not isinstance(data, dict):
                raise CloudReferenceError("cloud transport did not return a JSON object")
            return data
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            ANTHROPIC_MESSAGES_URL,
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise CloudReferenceError(
                mask_api_key(f"Anthropic HTTP {exc.code}: {detail}", self.api_key)
            ) from None


def _message_text(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in data.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        elif isinstance(block, str):
            parts.append(block)
    text = "".join(parts).strip()
    if not text:
        raise CloudReferenceError("cloud reference returned an empty message")
    return text


def build_cloud_adapter(
    *,
    model: str | None = None,
    scenario_id: str | None = None,
) -> AnthropicCloudAdapter:
    """Build an adapter from the environment. Raises when the flag or key is missing."""
    if not cloud_reference_enabled():
        raise CloudReferenceDisabled(
            "Cloud reference is off. Set PAYLOQ_CLOUD_BENCH=1 and "
            "ANTHROPIC_API_KEY. No live call was made."
        )
    return AnthropicCloudAdapter(
        api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        model=model or CLOUD_REFERENCE_MODEL,
        scenario_id=scenario_id,
    )
