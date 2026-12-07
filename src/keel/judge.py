"""LLM-as-judge checks.

String checks catch a lot, but some qualities are subjective: is the answer
helpful, is the tone right, did it actually follow the instruction. For those you
want a model to grade the output. keel does not ship an API client and does not
make network calls. You bring any callable `model(prompt) -> response_text`
(OpenAI, Anthropic, a local model, a stub in tests) and keel handles the
prompting, parsing, and scoring.

    judge = keel.llm_judge(my_model, rubric="helpful and correct, not evasive")

    @suite.check(name="quality")
    def quality(case, result):
        return judge(case, result)
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

from .core import Case, CheckOutcome, Result

Model = Callable[[str], Any]
PromptBuilder = Callable[[Case, Result], str]


def _default_prompt(rubric: str) -> PromptBuilder:
    def build(case: Case, result: Result) -> str:
        expected = "" if case.expected is None else f"Reference answer: {case.expected}\n"
        return (
            "You are grading an AI agent's answer. Be strict and consistent.\n"
            f"Grading rubric: {rubric}\n\n"
            f"User input: {case.input}\n"
            f"{expected}"
            f"Agent answer: {result.text}\n\n"
            "Reply with ONLY a single number from 0.0 (worst) to 1.0 (best)."
        )

    return build


def parse_score(text: Any) -> float:
    """Pull a 0..1 score out of a model's reply.

    Tolerant by design: accepts 0..1, 0..10, and 0..100 scales and clamps. A reply
    with no number scores 0.0, which correctly fails the check rather than passing
    silently.
    """
    m = re.search(r"\d*\.?\d+", str(text))
    if not m:
        return 0.0
    v = float(m.group(0))
    if v > 10:  # looks like a 0..100 scale
        v /= 100.0
    elif v > 1:  # looks like a 0..10 scale
        v /= 10.0
    return max(0.0, min(1.0, v))


def llm_judge(
    model: Model,
    rubric: str,
    *,
    name: str = "llm_judge",
    weight: float = 1.0,
    passing: float = 0.7,
    build_prompt: Optional[PromptBuilder] = None,
) -> Callable[[Case, Result], CheckOutcome]:
    """Build a check that scores the agent's output with an LLM grader.

    Args:
        model: callable taking a prompt string and returning the model's reply.
        rubric: what "good" means, in plain language.
        passing: minimum score (0..1) to count as a pass.
        build_prompt: optional custom prompt builder (case, result) -> str.
    """
    builder = build_prompt or _default_prompt(rubric)

    def check(case: Case, result: Result) -> CheckOutcome:
        try:
            reply = model(builder(case, result))
        except Exception as exc:
            return CheckOutcome(name, False, 0.0, weight, f"judge model error: {exc}")
        score = parse_score(reply)
        return CheckOutcome(name, score >= passing, score, weight, f"judge={score:.2f}")

    check.__name__ = name
    return check
