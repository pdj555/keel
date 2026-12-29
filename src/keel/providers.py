"""Ready-made `model(prompt) -> text` callables for the frontier APIs.

keel's core stays dependency-free. These adapters import the official SDK only
when you build one, so `import keel` never needs them:

    pip install "keel-evals[all]"

    judge = keel.llm_judge(keel.providers.anthropic(), rubric="correct and specific")
    judge = keel.llm_judge(keel.providers.xai(), rubric="correct and specific")

Every adapter raises on a refusal or an empty answer, so `llm_judge` fails the
check instead of scoring a non-answer. Pass `client=` to reuse or fake a client.

API references checked 2026-12-06:
  Anthropic  https://platform.claude.com/docs/en/build-with-claude/structured-outputs
  OpenAI     https://developers.openai.com/api/docs/guides/structured-outputs
  xAI        https://docs.x.ai/developers/model-capabilities/text/comparison
  OpenRouter https://openrouter.ai/docs/api-reference/overview
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

Model = Callable[[str], str]

XAI_BASE_URL = "https://api.x.ai/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ProviderError(RuntimeError):
    """The model declined or returned nothing a judge can score."""


def _require(module: str, extra: str) -> Any:
    try:
        return __import__(module)
    except ImportError as exc:  # pragma: no cover - exercised only without the SDK
        raise ImportError(f"keel.providers needs the '{module}' package: pip install {module}") from exc


def anthropic(
    model: str = "claude-opus-5-5",
    *,
    effort: str | None = "low",
    max_tokens: int = 16000,
    fallbacks: bool = True,
    client: Any = None,
) -> Model:
    """Claude. Reads `ANTHROPIC_API_KEY`.

    Args:
        model: Model ID. Pin it in CI.
        effort: How hard the model thinks. None uses the model's default.
        max_tokens: Longest reply.
        fallbacks: Let Anthropic rerun a declined request on another model
            instead of failing the check.
        client: Your own `anthropic.Anthropic` client.
    """
    if client is None:
        client = _require("anthropic", "anthropic").Anthropic()

    def call(prompt: str) -> str:
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if effort:
            kwargs["output_config"] = {"effort": effort}
        if fallbacks:
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"
            response = client.beta.messages.create(**kwargs)
        else:
            response = client.messages.create(**kwargs)
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            raise ProviderError(f"{model} refused to grade (category: {category})")
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise ProviderError(f"{model} returned no text (stop_reason: {response.stop_reason})")
        return text

    return call


def _responses(model: str, client: Any, max_output_tokens: int, extra: dict) -> Model:
    def call(prompt: str) -> str:
        response = client.responses.create(
            model=model, input=prompt, max_output_tokens=max_output_tokens, **extra
        )
        if getattr(response, "status", "completed") == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", None)
            raise ProviderError(f"{model} response incomplete ({reason})")
        text = response.output_text or ""
        if not text.strip():
            raise ProviderError(f"{model} returned no text")
        return text

    return call


def _openai_client(api_key: str | None, base_url: str | None) -> Any:
    sdk = _require("openai", "openai")
    return sdk.OpenAI(api_key=api_key, base_url=base_url)


def openai(model: str = "gpt-6-luna", *, max_output_tokens: int = 4000, client: Any = None) -> Model:
    """OpenAI. Reads `OPENAI_API_KEY`.

    Args:
        model: Model ID. Pin it in CI.
        max_output_tokens: Longest reply.
        client: Your own `openai.OpenAI` client.
    """
    client = client or _openai_client(None, None)
    return _responses(model, client, max_output_tokens, {})


def xai(model: str = "grok-4.7", *, max_output_tokens: int = 4000, client: Any = None) -> Model:
    """Grok, from xAI. Reads `XAI_API_KEY`.

    Args:
        model: Model ID. Pin it in CI.
        max_output_tokens: Longest reply.
        client: Your own `openai.OpenAI` client.
    """
    client = client or _openai_client(os.environ.get("XAI_API_KEY"), XAI_BASE_URL)
    return _responses(model, client, max_output_tokens, {})


def openrouter(
    model: str = "~x-ai/grok-latest", *, max_output_tokens: int = 4000, client: Any = None
) -> Model:
    """Any model on OpenRouter, as `provider/model`. Reads `OPENROUTER_API_KEY`.

    The default is an alias that moves when the provider releases a new model, which
    can move your scores.

    Args:
        model: Model ID. Pin it in CI.
        max_output_tokens: Longest reply.
        client: Your own `openai.OpenAI` client.
    """
    client = client or _openai_client(os.environ.get("OPENROUTER_API_KEY"), OPENROUTER_BASE_URL)
    return _responses(model, client, max_output_tokens, {})


def panel(*models: Model) -> Model:
    """Ask several models and use the median score.

    A reply without a readable score counts as 0. A model that raises is left
    out, and the panel raises only if every model did.

    Example:
        from keel.providers import anthropic, openai, panel

        judge = keel.llm_judge(panel(anthropic(), openai()), rubric="Correct and specific.")
    """
    if not models:
        raise ValueError("panel() needs at least one model")
    from .judge import parse_score

    def call(prompt: str) -> str:
        scores: list[float] = []
        errors: list[str] = []
        for member in models:
            try:
                scores.append(parse_score(member(prompt)))
            except Exception as exc:
                errors.append(str(exc))
        if not scores:
            raise ProviderError("every panel member failed: " + "; ".join(errors))
        scores.sort()
        mid = len(scores) // 2
        median = scores[mid] if len(scores) % 2 else (scores[mid - 1] + scores[mid]) / 2
        return f"{median:.4f}"

    return call
