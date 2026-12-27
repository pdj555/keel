"""Baselines and regression detection.

Save a run as a baseline; compare every later run against it. A regression is
reported per case, so a fix elsewhere can't hide a break.

With one run per case, a case regresses when it stops passing or its score
drops by more than `threshold`. With `trials`, a case regresses only when its
pass count drops significantly (exact tests, see `keel.stats`): an unchanged
sampled agent fails the gate with probability at most `alpha`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import stats
from .report import Report

Row = dict[str, Any]

_EPS = 1e-9  # 0.95 - 1.0 is -0.05000000000000004; a drop of exactly the threshold isn't one


@dataclass
class Diff:
    """What changed between two runs. `compare` returns it.

    Attributes:
        threshold: The score drop allowed.
        score_before: Overall score of the baseline.
        score_after: Overall score of the new run.
        regressions: One line for each thing that got worse.
        improvements: One line for each thing that got better.
        alpha: The false-alarm rate allowed, or None without trials.

    Example:
        before = suite.evaluate(cases, agent)
        after = suite.evaluate(cases, lambda query: "Open Settings to reset password.")
        diff = keel.compare(before, after)
        diff.ok  # False
        diff.regressions  # ['cancel: on_topic broke']
    """

    threshold: float
    score_before: float
    score_after: float
    regressions: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)
    alpha: float | None = None

    @property
    def ok(self) -> bool:
        """True if nothing regressed. This is the gate."""
        return not self.regressions

    @property
    def score_delta(self) -> float:
        """Change in the overall score."""
        return self.score_after - self.score_before

    def to_dict(self) -> dict[str, Any]:
        """The verdict as plain data. `keel diff --json` prints this."""
        return {
            "ok": self.ok,
            "score_before": self.score_before,
            "score_after": self.score_after,
            "threshold": self.threshold,
            "alpha": self.alpha,
            "regressions": self.regressions,
            "improvements": self.improvements,
        }

    def summary(self) -> str:
        """The verdict in one line, then one line per regression."""

        def count(n: int, word: str) -> str:
            return f"{n} {word}" + ("" if n == 1 else "s")

        if self.ok:
            head = "OK: no regressions"
            if self.improvements:
                head += f", {count(len(self.improvements), 'improvement')}"
            return head
        head = f"FAIL: {count(len(self.regressions), 'regression')}"
        return "\n".join([head] + [f"  {r}" for r in self.regressions])

    def to_markdown(self) -> str:
        """The verdict, regressions and improvements as Markdown."""
        gate = (
            f"exact tests at family-wise alpha {self.alpha:g}"
            if self.alpha is not None
            else f"score threshold {self.threshold:g}"
        )
        lines = [
            f"## keel: {'OK' if self.ok else 'FAIL'}",
            "",
            f"Score {self.score_before:.2f} -> {self.score_after:.2f}; {gate}.",
        ]
        for title, items in (("Regressions", self.regressions), ("Improvements", self.improvements)):
            if items:
                lines += ["", f"**{title}**", ""] + [f"- {i}" for i in items]
        return "\n".join(lines)


def compare(
    baseline: Report | dict | str,
    current: Report | dict,
    threshold: float = 0.05,
    *,
    alpha: float = 0.05,
) -> Diff:
    """Compare a run to a baseline, case by case.

    A removed case or check always counts as a regression. A gate that passes
    because the failing test was deleted is not a gate.

    Args:
        baseline: A `Report`, its dict, or the path of a saved one.
        current: The run to judge.
        threshold: With one run per case, the score drop that counts as a
            regression.
        alpha: With trials, the most often an unchanged agent may fail the gate.

    Raises:
        ValueError: The two runs used different trials, or `alpha` is not between
            0 and 1.

    Example:
        suite.evaluate(cases, agent).save("baseline.json")

        diff = keel.compare("baseline.json", suite.evaluate(cases, agent))
        assert diff.ok, diff.summary()
    """
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha!r}")
    base = _load(baseline)
    curr = current.to_dict() if isinstance(current, Report) else current
    check_trials(trials_in(base), trials_in(curr))
    removed, pairs = _match(base, curr)
    sampled = any(row.get("trials", 1) > 1 for row in base.get("cases", []) + curr.get("cases", []))
    worse, better = (_by_count if sampled else _by_run)(pairs, threshold, alpha)
    # A case that broke already says why the score fell. Only report the score when nothing else does.
    dropped = curr.get("score", 0.0) - base.get("score", 0.0) < -threshold - _EPS
    if dropped and not (sampled or removed or worse):
        worse.append(f"overall score: {base.get('score', 0.0):.2f} -> {curr.get('score', 0.0):.2f}")
    return Diff(
        threshold=threshold,
        score_before=base.get("score", 0.0),
        score_after=curr.get("score", 0.0),
        regressions=removed + worse,
        improvements=better,
        alpha=alpha if sampled else None,
    )


def trials_in(run: Row) -> int:
    """Runs per case in a saved run."""
    return max((case.get("trials", 1) for case in run.get("cases", [])), default=1)


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def check_trials(before: int, after: int) -> None:
    if before != after:
        # 4/5 against 0/1 is not significant, so a mismatch would hide breaks.
        raise ValueError(
            f"the baseline ran each case {_times(before)} and this run {_times(after)}; "
            "use the same trials or update the baseline"
        )


def _load(baseline: Report | dict | str) -> Row:
    if isinstance(baseline, Report):
        return baseline.to_dict()
    if isinstance(baseline, str):
        with open(baseline, encoding="utf-8") as f:
            return json.load(f)
    return baseline


def _index(rows: list[Row], key: str) -> dict[tuple[str, int], Row]:
    """Key rows by name and occurrence, so duplicate names still pair up in order."""
    out: dict[tuple[str, int], Row] = {}
    seen: dict[str, int] = {}
    for row in rows:
        name = row[key]
        out[(name, seen.get(name, 0))] = row
        seen[name] = seen.get(name, 0) + 1
    return out


def _match(base: Row, curr: Row) -> tuple[list[str], list[tuple[str, Row, Row]]]:
    """Removed checks and cases, and the (label, before, after) pairs that remain."""
    base_checks, curr_checks = base.get("by_check", {}), curr.get("by_check", {})
    gone = {name for name in base_checks if name not in curr_checks}
    removed = [f"check {name}: removed" for name in base_checks if name in gone]
    pairs = []
    after = _index(curr.get("cases", []), "label")
    for key, b in _index(base.get("cases", []), "label").items():
        c = after.get(key)
        if c is None:
            removed.append(f"{key[0]}: removed")
            continue
        outcomes = _index(c.get("outcomes", []), "name")
        removed += [
            f"{key[0]}: check {name} removed"
            for name, n in _index(b.get("outcomes", []), "name")
            if (name, n) not in outcomes and name not in gone
        ]
        pairs.append((key[0], b, c))
    return removed, pairs


def _counts(row: Row) -> tuple[int, int]:
    """(passes, trials); a single-run row counts 0 or 1."""
    n = row.get("trials", 1)
    return row.get("passes", n if row["passed"] else 0), n


def _rate(row: Row) -> str:
    k, n = _counts(row)
    return f"{k}/{n}"


def _checks(b: Row, c: Row, worse: bool) -> list[str]:
    """Checks whose pass count moved in one direction within a case."""
    after = _index(c.get("outcomes", []), "name")
    moved = []
    for key, o in _index(b.get("outcomes", []), "name").items():
        o2 = after.get(key)
        if o2 is None:
            continue
        (kb, nb), (ka, na) = _counts(o), _counts(o2)
        if (ka * nb < kb * na) if worse else (ka * nb > kb * na):
            moved.append(f"{key[0]} {ka}/{na}")
    if worse and c.get("crashes"):
        moved.append("crashed")
    return moved


def _by_run(pairs: list[tuple[str, Row, Row]], threshold: float, alpha: float) -> tuple[list[str], list[str]]:
    """One run per case: a check that stops passing regresses, and so does a
    score drop past `threshold`, even inside a case that was already failing."""
    worse, better = [], []
    for label, b, c in pairs:
        broke, fixed, down, up = [], [], [], []
        after = _index(c.get("outcomes", []), "name")
        for key, o in _index(b.get("outcomes", []), "name").items():
            o2 = after.get(key)
            if o2 is None:
                continue
            ds = o2["score"] - o["score"]
            moved = f"{key[0]} {o['score']:.2f} -> {o2['score']:.2f}"
            if o["passed"] and not o2["passed"]:
                broke.append(key[0])
            elif o2["passed"] and not o["passed"]:
                fixed.append(key[0])
            elif ds < -threshold - _EPS:
                down.append(moved)
            elif ds > threshold + _EPS:
                up.append(moved)
        notes_w = ([f"{', '.join(broke)} broke"] if broke else []) + down
        if c.get("crashes") and not b.get("crashes"):
            notes_w = ["crashed"]  # checks on a crashed run's empty output are noise
        notes_b = ([f"{', '.join(fixed)} fixed"] if fixed else []) + up
        ds = c["score"] - b["score"]
        score = f"score {b['score']:.2f} -> {c['score']:.2f}"
        if notes_w or ds < -threshold - _EPS:
            worse.append(f"{label}: " + "; ".join(notes_w or [score]))
        if notes_b or (ds > threshold + _EPS and not notes_w):
            better.append(f"{label}: " + "; ".join(notes_b or [score]))
    return worse, better


def _by_count(
    pairs: list[tuple[str, Row, Row]], threshold: float, alpha: float
) -> tuple[list[str], list[str]]:
    """Trials: a case regresses only on a significant drop in its pass count.

    One exact test per case, plus one across all cases for a drop spread thin.
    Tarone's correction keeps the family-wise false-alarm rate at most alpha.
    """
    strata = [stats.stratum(_counts(b), _counts(c)) for _, b, c in pairs]
    tests: list[tuple[list[stats.Stratum], str | None, Row | None, Row | None]] = [
        ([s], label, b, c) for s, (label, b, c) in zip(strata, pairs, strict=True)
    ]
    if len(pairs) > 1:
        tests.append((strata, None, None, None))

    def significant(worse: bool) -> list[str]:
        results = [stats.tail(group, lower=worse) for group, *_ in tests]
        level = stats.tarone([p_min for _, p_min in results], alpha)
        found = []
        for (group, label, b, c), (p, _) in zip(tests, results, strict=True):
            if p > level:
                continue
            if b is None or c is None:
                if found:  # a case already says so
                    continue
                kb = sum(k - x for x, _, k, _ in group)
                nb = sum(t - n for _, n, _, t in group)
                ka, na = sum(s[0] for s in group), sum(s[1] for s in group)
                found.append(f"all cases: {kb}/{nb} -> {ka}/{na}, p={p:.2g}")
            else:
                notes = _checks(b, c, worse)
                line = f"{label}: {_rate(b)} -> {_rate(c)}, p={p:.2g}"
                found.append(line + (f" ({', '.join(notes)})" if notes else ""))
        return found

    return significant(True), significant(False)
