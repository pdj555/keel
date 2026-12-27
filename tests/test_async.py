"""Async agents are awaited, runs overlap up to `concurrency`, and slow runs time out."""

import asyncio
import contextvars
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import keel


def suite():
    s = keel.Suite("a")
    s.check(lambda case, result: result.output == f"answer {case.input}", name="right")
    return s


class Peak:
    """Counts runs in flight at once."""

    def __init__(self):
        self.now = self.max = 0
        self.lock = threading.Lock()

    def __enter__(self):
        with self.lock:
            self.now += 1
            self.max = max(self.max, self.now)

    def __exit__(self, *exc):
        with self.lock:
            self.now -= 1


CASES = [keel.Case(i, name=f"c{i}") for i in range(16)]


def test_async_agent_is_awaited():
    async def agent(q):
        await asyncio.sleep(0)
        return f"answer {q}"

    report = suite().evaluate(CASES[:2], agent)
    assert report.pass_rate == 1.0
    assert report.cases[0].result.output == "answer 0"


def test_async_callable_object_is_awaited():
    class Agent:
        async def __call__(self, q):
            return f"answer {q}"

    assert suite().evaluate(CASES[:2], Agent()).pass_rate == 1.0


def test_async_runs_overlap_up_to_concurrency_and_keep_case_order():
    peak = Peak()

    async def agent(q):
        with peak:
            await asyncio.sleep(0.05)
        return f"answer {q}"

    start = time.perf_counter()
    report = suite().evaluate(CASES, agent, concurrency=8)
    wall = time.perf_counter() - start
    assert peak.max == 8
    assert wall < 0.05 * 16 / 2  # two waves, not sixteen
    assert [c.result.output for c in report.cases] == [f"answer {i}" for i in range(16)]


def test_sync_agents_run_in_threads_when_concurrent():
    peak = Peak()

    def agent(q):
        with peak:
            time.sleep(0.05)
        return f"answer {q}"

    report = suite().evaluate(CASES, agent, concurrency=4, trials=2)
    assert peak.max == 4
    assert report.pass_rate == 1.0 and report.trials == 2


def test_default_runs_one_at_a_time():
    peak = Peak()

    def agent(q):
        with peak:
            return f"answer {q}"

    suite().evaluate(CASES, agent)
    assert peak.max == 1


def test_a_run_past_the_timeout_fails_without_stalling_the_rest():
    async def agent(q):
        await asyncio.sleep(5 if q == 0 else 0)
        return f"answer {q}"

    start = time.perf_counter()
    report = suite().evaluate(CASES[:3], agent, timeout=0.1, concurrency=3)
    assert time.perf_counter() - start < 2
    slow = report.cases[0]
    assert slow.result.crashed and "TimeoutError" in slow.result.error and not slow.passed
    assert all(c.passed for c in report.cases[1:])


def test_aevaluate_inside_a_running_loop():
    async def agent(q):
        return f"answer {q}"

    async def main():
        with pytest.raises(RuntimeError, match="aevaluate"):
            suite().evaluate(CASES[:1], agent)
        return await suite().aevaluate(CASES[:2], agent, concurrency=2)

    assert asyncio.run(main()).pass_rate == 1.0


@pytest.mark.parametrize("bad", [0, -1, 1.5, True])
def test_concurrency_must_be_a_positive_integer(bad):
    with pytest.raises(ValueError, match="concurrency"):
        suite().evaluate(CASES[:1], lambda q: q, concurrency=bad)


def test_timeout_must_be_positive():
    with pytest.raises(ValueError, match="timeout"):
        suite().evaluate(CASES[:1], lambda q: q, timeout=0)


def test_a_hung_sync_agent_does_not_hang_evaluate():
    release = threading.Event()

    def agent(q):
        if q == 0:
            release.wait(10)  # a sync call we cannot interrupt
        return f"answer {q}"

    start = time.perf_counter()
    report = suite().evaluate(CASES[:2], agent, timeout=0.1, concurrency=2)
    release.set()
    assert time.perf_counter() - start < 2
    assert "TimeoutError" in report.cases[0].result.error
    assert report.cases[1].passed


def test_a_timed_out_sync_agent_does_not_starve_later_cases():
    suite = keel.Suite("s")
    suite.check(lambda case, result: not result.crashed, name="answered")

    def agent(i):
        if i == 0:
            time.sleep(3)
        return "ok"

    cases = [keel.Case(i, name=f"c{i}") for i in range(5)]
    start = time.perf_counter()
    report = suite.evaluate(cases, agent, timeout=0.3)
    assert time.perf_counter() - start < 2
    crashed = [c.case.name for c in report.cases if c.result.crashed]
    assert crashed == ["c0"]


def test_an_agents_own_timeout_error_is_a_crash_not_a_harness_failure():
    suite = keel.Suite("s")
    suite.check(lambda case, result: not result.crashed, name="answered")

    async def agent(_):
        raise TimeoutError("socket timed out")

    report = suite.evaluate([keel.Case(1), keel.Case(2)], agent)
    assert all(c.result.crashed for c in report.cases)
    assert "socket timed out" in report.cases[0].result.error

    timed = suite.evaluate([keel.Case(1)], agent, timeout=5)
    assert "socket timed out" in timed.cases[0].result.error


def test_a_nan_check_score_fails():
    suite = keel.Suite("s")
    suite.check(lambda case, result: float("nan"), name="similar")
    report = suite.evaluate([keel.Case(1)], lambda x: x)
    assert report.pass_rate == 0.0


def test_process_exits_with_a_hung_sync_agent_still_running(tmp_path):
    script = tmp_path / "hang.py"
    script.write_text(
        "import time, keel\n"
        "s = keel.Suite('s'); s.check(lambda c, r: True, name='ok')\n"
        "s.evaluate([keel.Case(1)], lambda x: time.sleep(60), timeout=0.2)\n"
        "print('done')\n"
    )
    start = time.perf_counter()
    src = str(Path(keel.__file__).parent.parent)
    env = {**os.environ, "PYTHONPATH": src}
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=30, env=env)
    assert out.stdout.strip() == "done", out.stderr
    assert time.perf_counter() - start < 10


def test_a_slow_check_does_not_time_out_or_slow_down_other_agent_calls():
    suite = keel.Suite("s")

    @suite.check
    def judge(case, result):
        time.sleep(0.15)
        return True

    async def agent(steps):
        for _ in range(steps):
            await asyncio.sleep(0.01)
        return "a"

    cases = [keel.Case(1 + i % 4 * 5) for i in range(12)]
    start = time.perf_counter()
    report = suite.evaluate(cases, agent, concurrency=6, timeout=0.6)
    assert report.crashes == 0
    assert time.perf_counter() - start < 1.5  # judged one at a time, the checks alone take 1.8s
    assert max(run.result.latency_ms for run in report.cases) < 550


def test_checks_see_the_callers_context_variables():
    user = contextvars.ContextVar("user", default="nobody")
    suite = keel.Suite("s")
    suite.check(lambda case, result: user.get() == "p", name="who")
    user.set("p")
    assert suite.evaluate([keel.Case(i) for i in range(3)], str, concurrency=3).pass_rate == 1.0
