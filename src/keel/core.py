"""Core data types for keel.

The whole library is built around three plain objects:

- Case:   one input you want to test the agent on (optionally with an expected).
- Result: what the agent produced, plus a trace of its steps, latency, tokens.
- Recorder: a lightweight handle you pass into your agent so it can record
            tool calls and steps. This is how keel sees inside the agent without
            forcing you onto a specific framework.

Everything is stdlib. No heavy dependencies, so it runs anywhere your agent runs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Case:
    """One input to try on the agent.

    Attributes:
        input: What the agent receives. Any type.
        name: Label in reports, and how a case is matched to the baseline. An
            unnamed case is matched by position.
        expected: What a good answer contains. Only your checks read it.
        meta: Anything else your checks need.

    Example:
        keel.Case("How do I reset my password?", name="reset", expected="reset password")
    """

    input: Any
    name: str = ""
    expected: Any = None
    meta: dict = field(default_factory=dict)

    def label(self, index: int = 0) -> str:
        """The name, or `case[index]` without one."""
        return self.name or f"case[{index}]"


@dataclass
class Step:
    """One thing the agent did, as logged on a `Recorder`.

    Attributes:
        kind: `"tool"`, `"llm"` or `"note"`.
        name: What was called.
        ok: False if it failed.
        detail: Free text.
        ms: How long it took, in milliseconds.
    """

    kind: str
    name: str
    ok: bool = True
    detail: str = ""
    ms: float = 0.0


@dataclass
class Result:
    """What the agent did with one case. Every check receives one.

    keel builds it from whatever the agent returns. An agent can also return a
    `Result` itself.

    Attributes:
        output: What the agent returned, or None if it crashed.
        steps: What the agent logged, in order.
        latency_ms: How long the call took, in milliseconds.
        tokens: Total tokens logged.
        error: The traceback if the agent raised or timed out, else None.

    Example:
        result = keel.Result("Open Settings.", tokens=900)
        result.text  # 'Open Settings.'
        result.crashed  # False
    """

    output: Any = None
    steps: list[Step] = field(default_factory=list)
    latency_ms: float = 0.0
    tokens: int = 0
    error: str | None = None

    @property
    def crashed(self) -> bool:
        """True if the agent raised or timed out."""
        return self.error is not None

    @property
    def tool_calls(self) -> int:
        """Number of tool calls logged."""
        return sum(1 for s in self.steps if s.kind == "tool")

    @property
    def tool_errors(self) -> int:
        """Number of tool calls logged with `ok=False`."""
        return sum(1 for s in self.steps if s.kind == "tool" and not s.ok)

    @property
    def text(self) -> str:
        """The output as a string, for text checks."""
        return self.output if isinstance(self.output, str) else str(self.output)


class Recorder:
    """Lets the agent log what it did, so checks can read it.

    keel passes one to any agent that accepts a second argument. An agent that
    takes only the input still gets its output, time and crashes measured.

    Example:
        def agent(query, log):
            page = search(query)
            log.tool("search", ok=bool(page), ms=120)
            return page
    """

    def __init__(self) -> None:
        self.steps: list[Step] = []
        self.tokens: int = 0

    def tool(self, name: str, ok: bool = True, detail: str = "", ms: float = 0.0) -> None:
        """Log a tool call."""
        self.steps.append(Step("tool", name, ok, detail, ms))

    def llm(self, name: str = "llm", tokens: int = 0, ms: float = 0.0) -> None:
        """Log a model call and add its tokens to the total."""
        self.tokens += int(tokens)
        self.steps.append(Step("llm", name, True, "", ms))

    def note(self, name: str, detail: str = "") -> None:
        """Log anything else."""
        self.steps.append(Step("note", name, True, detail))


@dataclass
class CheckOutcome:
    """What one check decided. Return one when a bool or a score is not enough.

    Attributes:
        name: Name of the check. `Suite.check` sets it.
        passed: Whether it passed.
        score: 0 to 1. Unset means 1 for a pass and 0 for a fail.
        weight: Share of the case's score. `Suite.check` sets it.
        detail: Why, shown beside a failure.

    Example:
        @suite.check
        def short(case, result):
            words = len(result.text.split())
            return keel.CheckOutcome("short", words <= 50, detail=f"{words} words")
    """

    name: str
    passed: bool
    score: float = math.nan
    weight: float = 1.0
    detail: str = ""

    def __post_init__(self) -> None:
        score = (1.0 if self.passed else 0.0) if math.isnan(self.score) else float(self.score)
        self.score = max(0.0, min(1.0, score))
