"""Async agents are awaited, runs overlap up to `concurrency`, and slow runs time out."""

import asyncio
import threading
import time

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
