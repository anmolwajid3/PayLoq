"""OpenRouter transport for the cloud reference judge.

The bench still records the judge as ``claude-sonnet-5-5``. The HTTP call uses
OpenRouter's slug ``anthropic/claude-sonnet-5.5`` on the OpenAI-compatible
chat completions API. This module does not read a key from disk.
"""

from __future__ import annotations

from typing import Any

from payloq_llm.cloud_anthropic import (
    CLOUD_REFERENCE_MODEL,
    OPENROUTER_CHAT_URL,
    OPENROUTER_MAX_TOKENS,
    OPENROUTER_MODEL_SLUG,
    AnthropicCloudAdapter,
    CloudReferenceError,
    mask_secrets,
)


def _flatten_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                kind = block.get("type")
                if kind in {None, "text", "output_text"}:
                    piece = block.get("text")
                    if piece is None:
                        piece = block.get("content")
                    parts.append(str(piece or ""))
        return "".join(parts).strip()
    return ""


def openrouter_message_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise CloudReferenceError("cloud reference returned an empty message")
    message = choices[0].get("message") or {}
    if not isinstance(message, dict):
        raise CloudReferenceError("cloud reference returned an empty message")
    content = _flatten_content(message.get("content"))
    if content:
        return content
    refusal = message.get("refusal")
    if refusal:
        safe = mask_secrets(str(refusal))
        raise CloudReferenceError(f"cloud reference refused the request: {safe}")
    raise CloudReferenceError("cloud reference returned an empty message")


class OpenRouterCloudAdapter(AnthropicCloudAdapter):
    """Chat completions client. The judge identity stays ``claude-sonnet-5-5``."""

    name = "openrouter"
    endpoint = OPENROUTER_CHAT_URL
    provider_label = "OpenRouter"
    transport_name = "openrouter"
    max_tokens = OPENROUTER_MAX_TOKENS

    def __init__(self, **kwargs: Any) -> None:
        provider_model = kwargs.pop("provider_model", None)
        super().__init__(**kwargs)
        # Default path keeps the recorded Sonnet identity and its OpenRouter slug.
        self.provider_model = provider_model or OPENROUTER_MODEL_SLUG
        if not provider_model:
            self.model = CLOUD_REFERENCE_MODEL

    def __repr__(self) -> str:
        return (
            f"OpenRouterCloudAdapter(model={self.model!r}, "
            f"provider_model={self.provider_model!r}, "
            f"scenario_id={self.scenario_id!r})"
        )

    def _build_request(
        self, content: str, *, system: str | None
    ) -> tuple[dict[str, Any], dict[str, str]]:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": content})
        payload: dict[str, Any] = {
            "model": self.provider_model,
            "max_tokens": self.max_tokens,
            "messages": messages,
        }
        # Sonnet-class Anthropic slugs require thinking. Omit the trace so
        # graders read the answer. Other catalog judges do not get that field.
        if str(self.provider_model).startswith("anthropic/"):
            payload["reasoning"] = {"exclude": True}
        headers = {
            "content-type": "application/json",
            "authorization": f"Bearer {self.api_key}",
            "x-title": "PayLoq",
        }
        return payload, headers

    def _parse_completion(self, data: dict[str, Any]) -> tuple[str, int, int]:
        text = openrouter_message_text(data)
        usage = data.get("usage") or {}
        tokens_in = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        return text, tokens_in, tokens_out

    def _extra_metrics(self) -> dict[str, Any]:
        return {
            "transport": self.transport_name,
            "provider_model": self.provider_model,
        }
