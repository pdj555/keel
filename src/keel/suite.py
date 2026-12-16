"""The Suite: register checks, run an agent over cases, get a Report.

Design goals:
- Framework agnostic. Your agent is any callable. It can take `input` or
  `(input, recorder)`. It can return a plain output or a fully formed Result.
- Never let a crashing agent crash the harness. A thrown exception becomes a
  Result with `error` set and a failing run, which is exactly what you want to
  catch.
- Agents are sampled. `trials` runs each case several times so the gate can
  compare pass counts instead of single draws.
"""

from __future__ import annotations

import inspect
import time
import traceback
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .core import Case, CheckOutcome, Recorder, Result
from .report import CaseReport, Report

CheckFn = Callable[[Case, Result], Any]


@dataclass
class _Check:
    name: str
    fn: CheckFn
    weight: float = 1.0

    def run(self, case: Case, result: Result) -> CheckOutcome:
        try:
            raw = self.fn(case, result)
        except Exception as exc:  # a check that throws is a failed check, not a crash
            return CheckOutcome(self.name, False, 0.0, self.weight, f"check raised: {exc}")
        return _normalize(self.name, self.weight, raw)


def _normalize(name: str, weight: float, raw: Any) -> CheckOutcome:
    if isinstance(raw, CheckOutcome):
        raw.weight = weight
        return raw
    if isinstance(raw, bool):
        return CheckOutcome(name, raw, 1.0 if raw else 0.0, weight)
    if isinstance(raw, (int, float)):
        score = max(0.0, min(1.0, float(raw)))
        return CheckOutcome(name, score >= 0.5, score, weight)
    if isinstance(raw, tuple) and len(raw) == 2:  # (passed, detail)
        passed, detail = raw
        return CheckOutcome(name, bool(passed), 1.0 if passed else 0.0, weight, str(detail))
    raise TypeError(
        f"check '{name}' returned {type(raw).__name__}; "
        "return a bool, a 0..1 float, a (passed, detail) tuple, or a CheckOutcome"
    )


class Suite:
    """A named collection of checks you run against an agent."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.checks: list[_Check] = []

    def check(self, fn: CheckFn | None = None, *, name: str | None = None, weight: float = 1.0):
        """Register a check. Use as @suite.check or @suite.check(weight=2)."""

        def wrap(f: CheckFn) -> CheckFn:
            self.checks.append(_Check(name or f.__name__, f, weight))
            return f

        return wrap(fn) if callable(fn) else wrap

    def evaluate(self, cases: Iterable[Case], agent: Callable, *, trials: int = 1) -> Report:
        """Run `agent` on every case, `trials` times each, and apply every check.

        A sampled agent gives different answers to the same input. Several trials
        per case let `compare` tell a real regression from a bad draw.
        """
        if not self.checks:
            raise ValueError("suite has no checks; register at least one with @suite.check")
        if isinstance(trials, bool) or not isinstance(trials, int) or trials < 1:
            raise ValueError(f"trials must be a positive integer, got {trials!r}")
        reports: list[CaseReport] = []
        for index, case in enumerate(cases):
            for trial in range(trials):
                result = _run_agent(agent, case)
                outcomes = [c.run(case, result) for c in self.checks]
                reports.append(CaseReport(case, result, outcomes, index, trial))
        return Report(suite=self.name, cases=reports)


def _wants_recorder(agent: Callable) -> bool:
    try:
        params = inspect.signature(agent).parameters
    except (TypeError, ValueError):
        return False
    return len(params) >= 2


def _run_agent(agent: Callable, case: Case) -> Result:
    rec = Recorder()
    start = time.perf_counter()
    try:
        if _wants_recorder(agent):
            raw = agent(case.input, rec)
        else:
            raw = agent(case.input)
        elapsed = (time.perf_counter() - start) * 1000.0
        if isinstance(raw, Result):
            # Agent built its own Result. Fill in latency if it did not.
            if raw.latency_ms == 0.0:
                raw.latency_ms = elapsed
            if not raw.steps and rec.steps:
                raw.steps = rec.steps
            if raw.tokens == 0 and rec.tokens:
                raw.tokens = rec.tokens
            return raw
        return Result(
            output=raw,
            steps=rec.steps,
            latency_ms=elapsed,
            tokens=rec.tokens,
        )
    except Exception:
        elapsed = (time.perf_counter() - start) * 1000.0
        return Result(
            output=None,
            steps=rec.steps,
            latency_ms=elapsed,
            tokens=rec.tokens,
            error=traceback.format_exc(limit=3).strip(),
        )
