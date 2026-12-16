"""The Suite: register checks, run an agent over cases, get a Report.

Design goals:
- Framework agnostic. Your agent is any callable. It can take `input` or
  `(input, recorder)`. It can return a plain output or a fully formed Result.
- Never let a crashing agent crash the harness. A thrown exception becomes a
  Result with `error` set and a failing run, which is exactly what you want to
  catch.
- Agents are sampled. `trials` runs each case several times so the gate can
  compare pass counts instead of single draws.
- Agents are slow and often async. Plain and `async def` agents both work, with
  `concurrency` runs in flight and an optional per-run `timeout`.
"""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import time
import traceback
from collections.abc import Callable, Iterable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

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

    def evaluate(
        self,
        cases: Iterable[Case],
        agent: Callable,
        *,
        trials: int = 1,
        concurrency: int = 1,
        timeout: float | None = None,
    ) -> Report:
        """Run `agent` on every case, `trials` times each, and apply every check.

        `agent` may be a plain function or an `async def`. Up to `concurrency`
        runs are in flight at once; a run that takes longer than `timeout`
        seconds fails. Results keep case order however runs finish.

        A sampled agent gives different answers to the same input. Several trials
        per case let `compare` tell a real regression from a bad draw.
        """
        if concurrency == 1 and timeout is None and not _is_async(agent):
            # The common local case needs no event loop or threads.
            self._validate(trials, concurrency, timeout)
            return Report(
                suite=self.name,
                cases=[
                    self._judge(i, case, t, _run_sync(agent, case))
                    for i, case in enumerate(cases)
                    for t in range(trials)
                ],
            )
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(
                self.aevaluate(cases, agent, trials=trials, concurrency=concurrency, timeout=timeout)
            )
        raise RuntimeError("evaluate() can't run inside an event loop; use `await suite.aevaluate(...)`")

    async def aevaluate(
        self,
        cases: Iterable[Case],
        agent: Callable,
        *,
        trials: int = 1,
        concurrency: int = 1,
        timeout: float | None = None,
    ) -> Report:
        """`evaluate` for code already inside an event loop."""
        self._validate(trials, concurrency, timeout)
        limit = asyncio.Semaphore(concurrency)
        # Our own pool, not the loop's default: a timed-out sync agent can't be
        # killed, and asyncio.run() would wait on the default pool for it.
        pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="keel")

        async def one(index: int, case: Case, trial: int) -> CaseReport:
            async with limit:
                result = await _run_agent(agent, case, timeout, pool)
            return self._judge(index, case, trial, result)

        try:
            runs = [one(i, case, t) for i, case in enumerate(cases) for t in range(trials)]
            return Report(suite=self.name, cases=list(await asyncio.gather(*runs)))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _validate(self, trials: int, concurrency: int, timeout: float | None) -> None:
        if not self.checks:
            raise ValueError("suite has no checks; register at least one with @suite.check")
        for name, value in (("trials", trials), ("concurrency", concurrency)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer, got {value!r}")
        if timeout is not None and timeout <= 0:
            raise ValueError(f"timeout must be positive, got {timeout!r}")

    def _judge(self, index: int, case: Case, trial: int, result: Result) -> CaseReport:
        return CaseReport(case, result, [c.run(case, result) for c in self.checks], index, trial)


def _wants_recorder(agent: Callable) -> bool:
    try:
        params = inspect.signature(agent).parameters
    except (TypeError, ValueError):
        return False
    return len(params) >= 2


def _is_async(agent: Callable) -> bool:
    if inspect.iscoroutinefunction(agent):
        return True
    call = getattr(type(agent), "__call__", None)  # noqa: B004 - want async def __call__, not callable()
    return not inspect.isfunction(agent) and inspect.iscoroutinefunction(call)


def _finish(raw: Any, rec: Recorder, start: float) -> Result:
    elapsed = (time.perf_counter() - start) * 1000.0
    if isinstance(raw, Result):
        # Agent built its own Result. Fill in what it left out.
        if raw.latency_ms == 0.0:
            raw.latency_ms = elapsed
        if not raw.steps and rec.steps:
            raw.steps = rec.steps
        if raw.tokens == 0 and rec.tokens:
            raw.tokens = rec.tokens
        return raw
    return Result(output=raw, steps=rec.steps, latency_ms=elapsed, tokens=rec.tokens)


def _failed(error: str, rec: Recorder, start: float) -> Result:
    elapsed = (time.perf_counter() - start) * 1000.0
    return Result(output=None, steps=rec.steps, latency_ms=elapsed, tokens=rec.tokens, error=error)


def _run_sync(agent: Callable, case: Case) -> Result:
    rec = Recorder()
    start = time.perf_counter()
    try:
        raw = agent(case.input, rec) if _wants_recorder(agent) else agent(case.input)
        if inspect.isawaitable(raw):  # a plain function that returned a coroutine
            raw = asyncio.run(_awaited(raw))
    except Exception:
        return _failed(traceback.format_exc(limit=3).strip(), rec, start)
    return _finish(raw, rec, start)


async def _awaited(raw: Any) -> Any:
    return await raw


async def _call(agent: Callable, case: Case, rec: Recorder, pool: Executor) -> Any:
    args = (case.input, rec) if _wants_recorder(agent) else (case.input,)
    if _is_async(agent):
        return await agent(*args)
    context = contextvars.copy_context()
    raw = await asyncio.get_running_loop().run_in_executor(pool, lambda: context.run(agent, *args))
    return await raw if inspect.isawaitable(raw) else raw


async def _run_agent(agent: Callable, case: Case, timeout: float | None, pool: Executor) -> Result:
    rec = Recorder()
    start = time.perf_counter()
    try:
        raw = await asyncio.wait_for(_call(agent, case, rec, pool), timeout)
    except asyncio.TimeoutError:
        return _failed(f"TimeoutError: no answer within {timeout:g}s", rec, start)
    except Exception:
        return _failed(traceback.format_exc(limit=3).strip(), rec, start)
    return _finish(raw, rec, start)
