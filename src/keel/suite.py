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
import contextlib
import contextvars
import inspect
import math
import threading
import time
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any

from .core import Case, CheckOutcome, Recorder, Result
from .report import CaseReport, Report

CheckFn = Callable[[Case, Result], Any]

# SystemExit too: an agent or check that calls sys.exit(0) must not end the run as a pass.
_CRASHES = (Exception, SystemExit)


@dataclass
class _Check:
    name: str
    fn: CheckFn
    weight: float = 1.0

    def run(self, case: Case, result: Result) -> CheckOutcome:
        try:
            raw = self.fn(case, result)
        except _CRASHES as exc:  # a check that throws is a failed check, not a crash
            return CheckOutcome(self.name, False, 0.0, self.weight, f"check raised: {exc}")
        return _normalize(self.name, self.weight, raw)


def _normalize(name: str, weight: float, raw: Any) -> CheckOutcome:
    if isinstance(raw, CheckOutcome):
        return replace(raw, name=name, weight=weight)
    if isinstance(raw, bool):
        return CheckOutcome(name, raw, 1.0 if raw else 0.0, weight)
    if isinstance(raw, (int, float)):
        score = float(raw)
        if math.isnan(score):
            return CheckOutcome(name, False, 0.0, weight, "check returned NaN")
        score = max(0.0, min(1.0, score))
        return CheckOutcome(name, score >= 0.5, score, weight)
    if isinstance(raw, tuple) and len(raw) == 2:  # (passed, detail)
        passed, detail = raw
        return CheckOutcome(name, bool(passed), 1.0 if passed else 0.0, weight, str(detail))
    raise TypeError(
        f"check '{name}' returned {type(raw).__name__}; "
        "return a bool, a 0..1 float, a (passed, detail) tuple, or a CheckOutcome"
    )


class Suite:
    """A named set of checks to run against an agent.

    Example:
        suite = keel.Suite("support-agent")

        @suite.check
        def on_topic(case, result):
            return keel.contains(result.text, case.expected)

        report = suite.evaluate(cases, agent)
        print(report.summary())
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self.checks: list[_Check] = []
        self._on_run: Callable[[], None] | None = None  # the CLI counts finished runs with this

    def check(self, fn: CheckFn | None = None, *, name: str | None = None, weight: float = 1.0):
        """Add a check. Use it as `@suite.check` or `@suite.check(name=..., weight=...)`.

        A check takes `(case, result)`. It returns a bool, a score from 0 to 1
        that passes at 0.5, a `(passed, detail)` pair, or a `CheckOutcome`. A
        check that raises, or returns NaN, fails.

        Args:
            fn: The check function.
            name: Name in reports. Defaults to the function's name.
            weight: How much it counts toward the case's score.

        Example:
            @suite.check(name="no_brush_off", weight=2)
            def helpful(case, result):
                return keel.not_contains(result.text, ["contact support", "not sure"])
        """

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
        """Run the agent on every case and apply every check.

        Args:
            cases: The cases to run. Results keep their order.
            agent: Any function or `async def` that takes the input, or the input
                and a `Recorder`.
            trials: Runs per case. Use more than 1 when the same input can get
                different answers.
            concurrency: Agent calls at once. Above 1, plain functions run in
                threads, so the agent and the checks must be thread-safe.
            timeout: Seconds before a call counts as a crash.

        Raises:
            ValueError: The suite has no checks, or a number is out of range.
            RuntimeError: Called inside an event loop. Use `aevaluate` there.

        Example:
            report = suite.evaluate(cases, agent, trials=10, concurrency=8, timeout=60)
            report.pass_rate  # 1.0
        """
        if concurrency == 1 and timeout is None and not _is_async(agent):
            # The common local case needs no event loop or threads.
            self._validate(trials, concurrency, timeout)
            runs = []
            for i, case in enumerate(cases):
                for t in range(trials):
                    result = _run_sync(agent, case)
                    runs.append(self._finished(i, case, t, result, self._judge(case, result)))
            return Report(suite=self.name, cases=runs)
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
        """`evaluate`, for code already inside an event loop."""
        self._validate(trials, concurrency, timeout)
        limit = asyncio.Semaphore(concurrency)

        async def one(index: int, case: Case, trial: int) -> CaseReport:
            async with limit:
                result = await _run_agent(agent, case, timeout)
                if concurrency == 1:
                    outcomes = self._judge(case, result)
                else:  # a slow check, such as a judge, must not hold up the other agent calls
                    outcomes = await _in_thread(lambda: self._judge(case, result))
            return self._finished(index, case, trial, result, outcomes)

        runs = [one(i, case, t) for i, case in enumerate(cases) for t in range(trials)]
        return Report(suite=self.name, cases=list(await asyncio.gather(*runs)))

    def _validate(self, trials: int, concurrency: int, timeout: float | None) -> None:
        if not self.checks:
            raise ValueError("suite has no checks; register at least one with @suite.check")
        for name, value in (("trials", trials), ("concurrency", concurrency)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer, got {value!r}")
        if timeout is not None and timeout <= 0:
            raise ValueError(f"timeout must be positive, got {timeout!r}")

    def _judge(self, case: Case, result: Result) -> list[CheckOutcome]:
        return [check.run(case, result) for check in self.checks]

    def _finished(
        self, index: int, case: Case, trial: int, result: Result, outcomes: list[CheckOutcome]
    ) -> CaseReport:
        if self._on_run:
            self._on_run()
        return CaseReport(case, result, outcomes, index, trial)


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
    except _CRASHES:
        return _failed(traceback.format_exc(limit=3).strip(), rec, start)
    return _finish(raw, rec, start)


async def _awaited(raw: Any) -> Any:
    return await raw


class _Crash:
    """An exception the agent raised, carried past keel's own timeout."""

    def __init__(self, error: str) -> None:
        self.error = error


def _in_thread(fn: Callable[[], Any]) -> asyncio.Future:
    """Run `fn` on its own daemon thread, with this task's context variables.

    A sync agent that hangs past its timeout can't be killed. On a daemon thread
    it neither holds up the runs after it nor keeps the process alive at exit.
    """
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    context = contextvars.copy_context()

    def settle(value: Any, error: BaseException | None) -> None:
        if future.done():
            return
        if error is None:
            future.set_result(value)
        else:
            future.set_exception(error)

    def work() -> None:
        try:
            value, error = context.run(fn), None
        except BaseException as exc:  # handed to the awaiting coroutine
            value, error = None, exc
        with contextlib.suppress(RuntimeError):  # loop closed: this run timed out long ago
            loop.call_soon_threadsafe(settle, value, error)

    threading.Thread(target=work, name="keel-agent", daemon=True).start()
    return future


async def _call(agent: Callable, case: Case, rec: Recorder) -> Any:
    try:
        args = (case.input, rec) if _wants_recorder(agent) else (case.input,)
        if _is_async(agent):
            return await agent(*args)
        raw = await _in_thread(lambda: agent(*args))
        return await raw if inspect.isawaitable(raw) else raw
    except _CRASHES:
        return _Crash(traceback.format_exc(limit=3).strip())


async def _run_agent(agent: Callable, case: Case, timeout: float | None) -> Result:
    rec = Recorder()
    start = time.perf_counter()
    try:
        raw = await asyncio.wait_for(_call(agent, case, rec), timeout)
    except asyncio.TimeoutError:  # only keel's: _call catches the agent's own
        return _failed(f"TimeoutError: no answer within {timeout:g}s", rec, start)
    if isinstance(raw, _Crash):
        return _failed(raw.error, rec, start)
    return _finish(raw, rec, start)
