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

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Case:
    """A single test input for the agent."""

    input: Any
    name: str = ""
    expected: Any = None
    meta: dict = field(default_factory=dict)

    def label(self, index: int = 0) -> str:
        return self.name or f"case[{index}]"


@dataclass
class Step:
    """One recorded action the agent took: a tool call, an LLM call, or a note."""

    kind: str  # "tool" | "llm" | "note"
    name: str
    ok: bool = True
    detail: str = ""
    ms: float = 0.0


@dataclass
class Result:
    """What the agent produced for a Case, plus an execution trace."""

    output: Any = None
    steps: list[Step] = field(default_factory=list)
    latency_ms: float = 0.0
    tokens: int = 0
    error: Optional[str] = None

    @property
    def crashed(self) -> bool:
        return self.error is not None

    @property
    def tool_calls(self) -> int:
        return sum(1 for s in self.steps if s.kind == "tool")

    @property
    def tool_errors(self) -> int:
        return sum(1 for s in self.steps if s.kind == "tool" and not s.ok)

    @property
    def text(self) -> str:
        """Best-effort string view of the output, for text checks."""
        return self.output if isinstance(self.output, str) else str(self.output)


class Recorder:
    """Passed into the agent so it can record what it did.

    Your agent code calls:

        rec.tool("search_db", ok=True, ms=42)
        rec.llm(tokens=900, ms=1200)
        rec.note("fell back to cache")

    keel uses these to compute tool-error rates, token spend, and step counts
    that your checks can assert on. If your agent ignores the recorder entirely,
    keel still measures output, latency, and crashes.
    """

    def __init__(self) -> None:
        self.steps: list[Step] = []
        self.tokens: int = 0

    def tool(self, name: str, ok: bool = True, detail: str = "", ms: float = 0.0) -> None:
        self.steps.append(Step("tool", name, ok, detail, ms))

    def llm(self, name: str = "llm", tokens: int = 0, ms: float = 0.0) -> None:
        self.tokens += int(tokens)
        self.steps.append(Step("llm", name, True, "", ms))

    def note(self, name: str, detail: str = "") -> None:
        self.steps.append(Step("note", name, True, detail))


@dataclass
class CheckOutcome:
    """The result of running one check against one Case/Result pair."""

    name: str
    passed: bool
    score: float = field(default=0.0)  # 0..1
    weight: float = 1.0
    detail: str = ""

    def __post_init__(self) -> None:
        # A bare pass/fail maps to a clean 1.0 / 0.0 score unless told otherwise.
        if self.score == 0.0 and self.passed:
            self.score = 1.0
        self.score = max(0.0, min(1.0, float(self.score)))
